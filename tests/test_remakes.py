import base64
import hashlib
import io
import json
import os
import queue
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from server import adapters, app, db as database, jobs, model_platforms, remakes, remake_media, remake_models, remake_motion, resource_limits, spending


class RemakeTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        for patcher in (patch.object(database, 'DB_PATH', str(Path(self.folder.name)/'test.db')),
                        patch.object(jobs, 'Q', queue.Queue(20))):
            patcher.start()
            self.addCleanup(patcher.stop)
        database.init()
        self.user = app.new_user('studio@example.test', role='admin')
        with database.db() as c:
            self.project = c.execute('SELECT id FROM projects WHERE user_id=?', (self.user,)).fetchone()[0]
        self.actor = {'id': 'actor', 'name': '人物', 'photo': b'image', 'portrait_uri': '',
                      'voice_uri': 'asset://sample-voice', 'voice': None}

    def set_option(self, key, value):
        with database.db() as c:
            c.execute('UPDATE settings SET value=? WHERE key=?', (database.dumps(value), key))

    def submit(self, work, kind, **args):
        revision = remakes.detail(self.project, work)['revision']
        return jobs.submit(self.user, self.project, 'remake_'+kind, {'remake_id':work, 'revision':revision, **args})

    def test_board_edit_counts_utf8_bytes_and_preserves_revision_at_quota(self):
        work = remakes.create(self.user, self.project, {'sample': True})
        shot = {'prompt': '短', 'dialogue': '原台词', 'seconds': 4}
        serialized = database.dumps({'shots': [shot]})
        with database.db() as c:
            c.execute("UPDATE video_remakes SET stage='board',data=? WHERE id=?", (serialized, work))
            size = resource_limits.usage(c, self.user)
            self.assertEqual(size, len(serialized.encode()))
        edit = {'revision': 0, 'shots': [{**shot, 'prompt': '短句'}]}
        with patch.dict(os.environ, {'DAOLOOK_USER_STORAGE_BYTES': str(size + 2)}):
            with self.assertRaisesRegex(ValueError, '存储'):
                remakes.update_board(self.project, work, edit)
        unchanged = remakes.detail(self.project, work)
        self.assertEqual((unchanged['revision'], unchanged['shots']), (0, [shot]))
        with patch.dict(os.environ, {'DAOLOOK_USER_STORAGE_BYTES': str(size + 3)}):
            remakes.update_board(self.project, work, edit)
        self.assertEqual(remakes.detail(self.project, work)['shots'], edit['shots'])

    def test_remote_actor_assets_require_the_callers_video_platform(self):
        self.set_option('mode', 'live')
        member = app.new_user('member@example.test', verified=True)
        base = 'https://video.example/v1'
        def save(owner, key):
            with patch.object(adapters, 'request_json', return_value={'data': ['seedance-2']}):
                return model_platforms.operate(owner, owner or self.user, 'save', {'base_url': base, 'api_key': key})['id']
        shared = save(None, 'site-key')
        save(self.user, 'other-personal-key')
        with database.db() as c:
            project = c.execute('SELECT id FROM projects WHERE user_id=?', (member,)).fetchone()[0]
            c.execute('INSERT INTO remake_actors VALUES (?,?,?,?,?,?,?)',
                      ('person', project, '人物', b'photo', None, '', 'asset://studio-voice'))
        work = remakes.create(member, project, {'url': 'https://media.example/sample.mp4'})
        shot = {'seconds': 4, 'dialogue': '拍摄台词'}
        with database.db() as c:
            c.execute("UPDATE video_remakes SET stage='board',data=? WHERE id=?",
                      (database.dumps({'actor_id': 'person', 'has_voice': True, 'shots': [shot]}), work))
        payload = {'remake_id': work, 'revision': 0, 'sound': 'actor'}
        with spending.scope(self.user), self.assertRaisesRegex(ValueError, '我的模型平台'):
            jobs.submit(member, project, 'remake_render', payload, actor=self.user)
        with database.db() as c:
            self.assertEqual(c.execute('SELECT frozen FROM credit_accounts WHERE user_id=?', (member,)).fetchone()[0], 0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM tasks').fetchone()[0], 0)

        handle = {'id': 'movie', 'base': base, 'provider': shared, 'model': 'seedance-2'}
        with spending.scope(member), patch.object(adapters, 'request_json', return_value={'id': 'movie'}) as transport:
            for kind in ('image_url', 'audio_url'):
                media = [{'type': kind, kind: {'url': 'asset://studio-reference'}}]
                with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, '我的模型平台'):
                    remake_models.start_video(media, 4, 'actor')
            with self.assertRaisesRegex(ValueError, '我的模型平台'):
                remake_models.video_result(handle, library=True)
            transport.assert_not_called()
            local = [{'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,aW1n'}}]
            self.assertEqual(remake_models.start_video(local, 4, 'silent')['provider'], shared)
            private = save(member, 'member-key')
            self.assertEqual(remake_models.start_video(media, 4, 'actor')['provider'], private)
            self.assertEqual(transport.call_args.args[1], 'member-key')
            task = jobs.submit(member, project, 'remake_render', payload)
            signature = hashlib.sha256(database.dumps([shot, 'person', 'actor', False]).encode()).hexdigest()
            with database.db() as c:
                c.execute('INSERT INTO remake_segments VALUES (?,?,?,?,?)',
                          (work, 0, signature, database.dumps(handle), b'previous clip'))
            transport.reset_mock()
            with self.assertRaisesRegex(ValueError, '我的模型平台'):
                jobs.run(task)
            transport.assert_not_called()

    def test_missing_optical_flow_runtime_keeps_intervals_and_no_verdict(self):
        with patch.dict(os.environ, {'DAOLOOK_MOTION_PYTHON':str(Path(self.folder.name)/'missing-python')}):
            observed = remake_motion.observe('original.mp4', [(10,20)])[0]
            self.assertEqual(observed, {'start':13.8,'end':16.2,'status':'unavailable'})
            result, = remake_motion.compare('final.mp4',[{'start':10,'end':20,'seconds':5,'source_motion':observed}])
            self.assertEqual(result, {'start':1.9,'end':3.1,'status':'unavailable'})

    @unittest.skipUnless(shutil.which('ffmpeg'), 'local media runtime required')
    def test_openmotion_tracks_displacement_and_flags_still_output_at_matched_phase(self):
        python = os.getenv('DAOLOOK_MOTION_PYTHON') or (remake_motion.LOCAL_PYTHON if remake_motion.LOCAL_PYTHON.is_file() else sys.executable)
        if subprocess.run([python,'-I','-c','import cv2, numpy'],capture_output=True).returncode:
            self.skipTest('install requirements-motion.txt for optical flow')
        path = Path(self.folder.name)
        frame = path/'texture.pgm'
        frame.write_bytes(b'P5\n360 200\n255\n' + random.Random(42).randbytes(360*200))
        for name, crop_x in [('reference','10+12*t'),('still','10')]:
            remake_media.ff('-loop','1','-framerate','24','-i',frame,'-t','8',
                            '-vf',f'crop=240:160:x={crop_x}:y=8',*remake_media.ENCODE,path/(name+'.mp4'))
        observed, = remake_motion.observe(path/'reference.mp4',[(1,5)])
        self.assertEqual(observed['status'],'measured')
        self.assertGreater(observed['spanPercent'],8)
        shot = {'start':1,'end':5,'seconds':8,'source_motion':observed}
        still, = remake_motion.compare(path/'still.mp4',[shot])
        self.assertEqual((still['start'],still['end']),(1.6,6.4))
        self.assertIs(still['possibleSuppressedMotion'],True)
        remake_media.ff('-i',path/'reference.mp4','-vf',"drawbox=color=gray:t=fill:enable='gte(t,3.25)'",
                        *remake_media.ENCODE,path/'cut.mp4')
        shorter, = remake_motion.observe(path/'cut.mp4',[(1,5)])
        self.assertEqual(shorter['requestedWindow'],[1.8,4.2])
        self.assertEqual((shorter['start'],shorter['end']),(1.8,3.0))
        matched, = remake_motion.compare(path/'still.mp4',[dict(shot,source_motion=shorter)])
        self.assertEqual((matched['start'],matched['end']),(1.6,4.0))
        remake_media.ff('-f','lavfi','-i','color=c=gray:s=240x160:r=24','-t','3',*remake_media.ENCODE,path/'flat.mp4')
        flat, = remake_motion.observe(path/'flat.mp4',[(0,3)])
        self.assertEqual(flat['status'],'unresolved')
        same, = remake_motion.compare(path/'still.mp4',[dict(shot,source_motion=flat)])
        self.assertIsNone(same['possibleSuppressedMotion'])

    def test_source_validation_project_scope_and_atomic_stage_admission(self):
        work = remakes.create(self.user, self.project, {'sample':True})
        with self.assertRaisesRegex(ValueError, '真实服务'):
            remakes.create(self.user, self.project, {'url':'https://public.example/u.mp4'})
        with self.assertRaises(ValueError):
            remakes.create(self.user, self.project, {}, upload=b'not media')
        with self.assertRaises(ValueError):
            remakes.detail('other-project', work)
        with self.assertRaises(ValueError):
            self.submit(work, 'render', sound='native')
        task = self.submit(work, 'analyze')
        with self.assertRaises(ValueError):
            remakes.delete(self.project, work, 0)
        with self.assertRaises(ValueError):
            self.submit(work, 'analyze')
        jobs.cancel(task, self.user)
        remakes.delete(self.project, work, 0)
        with database.db() as c:
            self.assertEqual(tuple(c.execute('SELECT balance,frozen FROM credit_accounts').fetchone()), (100,0))

    def test_certified_identity_voice_and_silent_reference_roles(self):
        shot = {'scene':'窗边','camera':'近景','action':'抬手','prompt':'保持构图','dialogue':'你好'}
        actor = {**self.actor, 'portrait_uri':'asset://actor-photo'}
        content = remake_models.video_content(shot, b'reviewed', actor, 'actor', b'room', b'muted')
        self.assertEqual([p['role'] for p in content[1:]],
                         ['reference_image','reference_image','reference_audio','reference_video'])
        self.assertEqual(content[1]['image_url']['url'], 'asset://actor-photo')
        self.assertEqual(content[2]['image_url']['url'], remake_models.inline('image/jpeg', b'room'))
        self.assertEqual(content[3]['audio_url']['url'], 'asset://sample-voice')
        simple = remake_models.video_content(shot, b'reviewed', self.actor, 'native')
        self.assertEqual(simple[1]['role'], 'first_frame')
        self.assertEqual(len(simple), 2)
        wardrobe = remake_models.video_content(shot, b'reviewed', actor, 'actor', b'room', b'muted', b'garment')
        self.assertEqual([p['role'] for p in wardrobe[1:]], ['reference_image']*3+['reference_audio','reference_video'])
        self.assertEqual(wardrobe[3]['image_url']['url'],remake_models.inline('image/jpeg',b'garment'))
        self.assertIn('参考图3',wardrobe[0]['text'])
        with self.assertRaises(ValueError):
            remake_models.video_content(shot, b'reviewed', {**self.actor,'voice_uri':''}, 'actor')

    def test_style_evidence_requires_known_fields_and_allows_unknown_layers(self):
        plan = remakes.sample_shots([(0,4)], False)
        remake_models.validate_plan(plan, 1)
        self.assertFalse(any(plan['visual_style'].values()))
        shot = plan['shots'][0]
        self.assertEqual(remake_models.visual_prompt(shot, plan['visual_style']), remake_models.visual_prompt(shot))
        for change in ({'主体': '不属于风格的字段'}, {'构图': ['近景']}, {'光线': '字' * 121}, {'排版': 'null'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                remake_models.validate_plan({**plan, 'visual_style': {**plan['visual_style'], **change}}, 1)

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'local media runtime required')
    def test_variant_is_independent_and_garment_snapshot_survives_asset_deletion(self):
        self.set_option('mode','live')
        self.set_option('provider',{'enabled':True,'api_key':'fixture','base_url':'https://models.example/v3','model':'vision'})
        original = database.uid()
        photo = (remakes.RESOURCES/'example-0.jpg').read_bytes()
        shot = {**remakes.sample_shots([(0,4)],False)['shots'][0], 'start':0,'end':4,'at':2}
        saved = {'origin':'upload','duration':4,'summary':'原片','actor_id':'source','actor_name':'原片人物','has_voice':False,
                 'shots':[shot],'output_motion':[{'status':'unavailable'}],'sound':'silent'}
        with database.db() as c:
            c.execute('INSERT INTO video_remakes VALUES (?,?,?,?,?,?,?,?,?)',
                      (original,self.project,'春装','live','complete',3,database.dumps(saved),None,database.now()))
            for slot, raw in [('original',b'original'),('final',b'final'),('board-0',photo),('frame-0',photo),('motion-0',b'clip')]:
                remakes.save_blob(c,original,slot,raw)
            c.execute('UPDATE model_routes SET config=? WHERE kind=?',
                      (database.dumps({'primary':{'provider':'default','model':'image'}}),'remake_image'))
            for item in ('actor-photo','garment-photo'):
                c.execute('INSERT INTO assets VALUES (?,?,?,?,?,?)',
                          (item,self.project,item,'图片',remake_models.inline('image/jpeg',photo),database.now()))
        from server import workbench
        mark = dict(id=original,action="mark",revision=3,shot=0,status="changes")
        workbench.change(self.project,self.user,mark)
        self.assertEqual(remakes.detail(self.project,original)["marks"],{"0":"changes"})
        with self.assertRaises(ValueError):
            workbench.change(self.project,self.user,dict(mark,revision=1))
        with self.assertRaises(ValueError):
            workbench.change(self.project,self.user,dict(mark,shot=100))
        request = {'revision':3,'request_id':'1'*32}
        with self.assertRaises(ValueError):
            remakes.variant(self.user,'other-project',original,request)
        with patch.dict(os.environ,{'DAOLOOK_USER_STORAGE_BYTES':'1'}), self.assertRaisesRegex(ValueError,'额度'):
            remakes.variant(self.user,self.project,original,request)
        duplicate = remakes.variant(self.user,self.project,original,request)
        self.assertEqual(duplicate,remakes.variant(self.user,self.project,original,request))
        twin = remakes.detail(self.project,duplicate)
        self.assertEqual((twin['stage'],twin['variant_number'],twin['shots']),('board',2,[shot]))
        self.assertNotIn('output_motion',twin)
        self.assertEqual(twin['marks'],{'0':'changes'})
        with self.assertRaises(ValueError):
            remakes.blob(duplicate,'final')
        with database.db() as c:
            self.assertEqual(c.execute('SELECT balance FROM credit_accounts').fetchone()[0],100)
        with self.assertRaises(ValueError):
            self.submit(duplicate,'board',actor_id='source',garment_asset_id='not-my-asset')
        actor=remakes.create_actor(self.user,self.project,{'asset_id':'actor-photo','name':'新人物'})
        old=self.submit(duplicate,'board',actor_id='source',garment_asset_id='garment-photo')
        old_slot=remakes.board_prefix('source',hashlib.sha256(photo).hexdigest())+'0-board'
        jobs.cancel(old,self.user)
        with database.db() as c:
            remakes.save_blob(c,duplicate,old_slot,b'old preparation')
            replacement=(remakes.RESOURCES/'example-2.jpg').read_bytes()
            c.execute("UPDATE assets SET content=? WHERE id='garment-photo'",(remake_models.inline('image/jpeg',replacement),))
        task=self.submit(duplicate,'board',actor_id='source',garment_asset_id='garment-photo')
        with self.assertRaises(ValueError):
            remakes.blob(duplicate,old_slot)
        with database.db() as c:
            c.execute("DELETE FROM assets WHERE id='garment-photo'")
        with patch.object(remake_models,'keyframe',return_value=(photo,'fixture/image')) as generate:
            jobs.run(task)
            refs,prompt=generate.call_args.args
            self.assertEqual(len(refs),2)
            self.assertIn('沿用图1中的出镜人物',prompt)
            jobs.run(self.submit(duplicate,'board',actor_id=actor,garment_asset_id='garment-photo'))
            refs,prompt=generate.call_args.args
            self.assertEqual(len(refs),3)
            self.assertIn('以图3的商品为准',prompt)
            with zipfile.ZipFile(io.BytesIO(remakes.prompt_pack(self.project,duplicate))) as pack:
                self.assertEqual(pack.read('wardrobe/garment.jpg'),remakes.blob(duplicate,'garment'))
                self.assertIn('wardrobe/garment.jpg',pack.read('DESIGN.md').decode())
            jobs.run(self.submit(duplicate,'board',actor_id=actor))
            self.assertEqual(len(generate.call_args.args[0]),2)
        self.assertEqual(remakes.detail(self.project,original)['stage'],'complete')
        self.assertEqual(remakes.blob(original,'final'),b'final')
        with self.assertRaises(ValueError):
            remakes.blob(duplicate,'garment')

    def test_budget_defaults_and_studio_prices(self):
        operation = 'video:default/example'
        self.set_option('studio_prices', spending.studio_prices({operation:{'per_call': 2000}}))
        with patch.dict('os.environ', {'DAOLOOK_EXTERNAL_PRICES':'{}'}), spending.scope(self.user, paid=True):
            remote = spending.reserve(operation, {})
            spending.finish(remote)
            with self.assertRaises(spending.BudgetExceeded):
                spending.reserve('video:default/unknown', {})
        with database.db() as c:
            self.assertEqual(c.execute('SELECT reserved FROM external_calls').fetchone()[0], 2000)
        with self.assertRaises(ValueError):
            spending.studio_prices({operation:{'per_call':-1}})
        with self.assertRaises(ValueError):
            spending.studio_prices({'model:default/vision':{'per_call':1}})
        self.set_option('provider', {'enabled': True,'api_key':'fixture','model':'text-only','image_model':'legacy-cover'})
        self.assertEqual(adapters.candidates('remake_image'), [])
        self.assertEqual(adapters.candidates('remake_video'), [])
        self.assertEqual(adapters.candidates('remake_vision')[0][2], 'text-only')

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'local media runtime required')
    def test_live_contract_review_resume_audio_and_private_pack(self):
        self.set_option('mode', 'live')
        self.set_option('provider', {'enabled':True,'api_key':'fixture','base_url':'https://models.example/v3','model':'vision'})
        photo = (remakes.RESOURCES/'example-0.jpg').read_bytes()
        with database.db() as c:
            for kind, model in [('remake_image','studio-image'),('remake_video','studio-video')]:
                c.execute('UPDATE model_routes SET config=? WHERE kind=?',
                          (database.dumps({'primary':{'provider':'default','model':model}}), kind))
            c.execute('INSERT INTO assets VALUES (?,?,?,?,?,?)',
                      ('photo',self.project,'人物','图片',remake_models.inline('image/jpeg',photo),database.now()))
        actor = remakes.create_actor(self.user,self.project,{'name':'出镜者','asset_id':'photo','voice_uri':'sample-voice'})
        source = remakes.RESOURCES/'sample.mp4'
        clip = Path(self.folder.name)/'clip.mp4'
        remake_media.ff('-i', source, '-f', 'lavfi', '-i', 'sine=frequency=350:duration=4', '-t', '4',
                        '-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac',clip)
        calls, posted, polls = [], [], []
        def request(url, key='', payload=None, timeout=60, billing=None):
            calls.append((url,billing))
            if url.endswith('/chat/completions'):
                prompt = json.loads(payload['messages'][1]['content'][0]['text'])
                images = payload['messages'][1]['content'][1:]
                self.assertEqual(len(prompt['逐镜运动观测']),len(images))
                self.assertTrue(all(p['image_url']['url'].startswith('data:image/jpeg;') for p in images))
                plan = remakes.sample_shots([(0,4)]*len(images),False)
                plan['visual_style'].update({'光线':'柔和的侧光', '排版':'原字粗体右齐'})
                return {'choices':[{'message':{'content':json.dumps(plan)}}]}
            if url.endswith('/images/generations'):
                self.assertEqual(len(payload['image']), 2)
                self.assertIn('柔和的侧光', payload['prompt'])
                self.assertNotIn('原字粗体右齐', payload['prompt'])
                return {'data':[{'b64_json':base64.b64encode(photo).decode()}]}
            if url.endswith('/contents/generations/tasks'):
                posted.append(payload)
                self.assertTrue(payload['generate_audio'])
                self.assertIn('柔和的侧光', payload['content'][0]['text'])
                self.assertNotIn('原字粗体右齐', payload['content'][0]['text'])
                self.assertEqual(payload['content'][-1]['role'], 'reference_video')
                return {'id':'remote-'+str(len(posted))}
            polls.append(url.rsplit('/',1)[1])
            if polls.count('remote-2') == 1 and polls[-1] == 'remote-2':
                raise ValueError('暂时无法读取任务状态')
            return {'status':'succeeded','content':{'video_url':'https://media.example/render.mp4'}}
        def download(url, *args, **kwargs):
            return clip.read_bytes() if url.endswith('/render.mp4') else source.read_bytes()
        work = remakes.create(self.user,self.project,{'url':'https://media.example/source.mp4','transcript':'手动提供的文字'})
        with patch.object(adapters,'request_json',side_effect=request), patch.object(adapters,'download_media',side_effect=download):
            jobs.run(self.submit(work,'analyze'))
            analysis = remakes.detail(self.project,work)
            self.assertEqual(analysis['stage'],'analyzed')
            self.assertEqual(analysis['transcript_source'],'手动提供')
            self.assertGreaterEqual(len(analysis['shots']),2)
            jobs.run(self.submit(work,'board', actor_id=actor))
            board = remakes.detail(self.project,work)
            edited = [dict(s,dialogue='已确认的新台词',seconds=4) for s in board['shots']]
            remakes.update_board(self.project,work,{'revision':board['revision'],'shots':edited})
            with self.assertRaises(ValueError):
                remakes.update_board(self.project,work,{'revision':board['revision'],'shots':edited})
            with zipfile.ZipFile(io.BytesIO(remakes.prompt_pack(self.project,work))) as pack:
                self.assertEqual(json.loads(pack.read('style.json')), analysis['visual_style'])
                self.assertIsNone(analysis['visual_style']['材质与形状'])
                self.assertIn('原字粗体右齐', pack.read('DESIGN.md').decode())
                self.assertEqual(pack.read('分镜提示词.txt').decode().count('柔和的侧光'), len(edited))
                self.assertIn('已确认的新台词', pack.read('分镜提示词.txt').decode())
                self.assertIn('已确认的新台词', pack.read('MOTION.md').decode())
                inventory = json.loads(pack.read('motion-package.json'))
                self.assertEqual(inventory['specVersion'],'0.2')
                self.assertEqual({f['path'] for f in inventory['files']},set(pack.namelist())-{'motion-package.json'})
                for item in inventory['files']:
                    self.assertEqual(item['sha256'],hashlib.sha256(pack.read(item['path'])).hexdigest())
                evidence = json.loads(pack.read('motion-evidence.json'))['shots']
                self.assertTrue(all(s['source'] and s['output'] is None for s in evidence))
                motion = Path(self.folder.name)/'muted.mp4'
                motion.write_bytes(pack.read('shot-01/motion.mp4'))
                self.assertFalse(remake_media.movie(motion)[1])
                self.assertIn('shot-01/board.jpg',pack.namelist())
            task = self.submit(work,'render',sound='actor',motion=True)
            with self.assertRaisesRegex(ValueError,'暂时'):
                jobs.run(task)
            jobs.fail(task,'暂时无法读取任务状态')
            self.assertEqual(remakes.detail(self.project,work)['stage'],'board')
            jobs.run(self.submit(work,'render',sound='actor',motion=True))
        result = remakes.detail(self.project,work)
        self.assertEqual(result['stage'],'complete')
        version = remakes.variant(self.user, self.project, work, {'revision': result['revision'], 'request_id': 'b'*32})
        self.assertEqual(remakes.detail(self.project, version)['visual_style'], analysis['visual_style'])
        remakes.delete(self.project, version, 0)
        self.assertEqual(len(result['output_motion']),len(edited))
        with zipfile.ZipFile(io.BytesIO(remakes.prompt_pack(self.project,work))) as pack:
            comparisons = json.loads(pack.read('motion-evidence.json'))['shots']
            self.assertTrue(all(s['source'] and s['output'] for s in comparisons))
        self.assertEqual(len(posted),len(edited))
        self.assertEqual(polls.count('remote-1'),1)
        self.assertEqual(polls.count('remote-2'),2)
        self.assertTrue(any(op=='video:default/studio-video' for _,op in calls))
        finished = Path(self.folder.name)/'final.mp4'
        finished.write_bytes(remakes.blob(work,'final'))
        seconds,audio = remake_media.movie(finished)
        self.assertTrue(audio)
        self.assertAlmostEqual(seconds,len(edited)*4,delta=.2)
        with database.db() as c:
            self.assertEqual(tuple(c.execute('SELECT balance,frozen FROM credit_accounts').fetchone()),(63,0))
        remakes.delete(self.project,work,result['revision'])
        remakes.delete_actor(self.project,actor)
        with database.db() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM remake_media').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM remake_segments').fetchone()[0],0)


if __name__ == '__main__':
    unittest.main()
