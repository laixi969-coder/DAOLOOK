import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import Mock, patch

from server import adapters, app, db as database, model_catalog, model_platforms as platforms, public_dns, resource_limits, secret_store, spending


class PlatformTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        override=patch.object(database,'DB_PATH',str(Path(folder.name)/'app.db'))
        override.start()
        self.addCleanup(override.stop)
        database.init()
        self.admin=app.new_user('root@platform.test',role='admin')
        self.user=app.new_user('member@platform.test')
        self.other=app.new_user('other@platform.test')
        self.base='https://platform.example/v1'

    def test_sync_routes_private_credentials_and_retry(self):
        listing={'data':[{'id':s} for s in ('chat-1','qwen-vl-2','doubao-seedream-4-5','doubao-seedance-2-0','whisper-1')]}
        with patch.object(adapters,'request_json',return_value=listing) as network:
            global_id=platforms.operate(None,self.admin,'save',{'base_url':self.base,'api_key':'operator'})['id']
            private_id=platforms.operate(self.user,self.user,'save',{'base_url':self.base,'api_key':'member-secret'})['id']
            self.assertEqual([m[2] for m in adapters.candidates('remake_vision')],['qwen-vl-2'])
            with spending.scope(self.user):
                self.assertEqual(adapters.candidates('remake_image')[0][0],private_id)
                self.assertEqual(adapters.transcription_provider()[0],private_id)
                self.assertEqual(platforms.runtime(private_id)['api_key'],'member-secret')
            with spending.scope(self.other):
                self.assertEqual(adapters.candidates('remake_video')[0][0],global_id)
                self.assertEqual(platforms.runtime(private_id),{})
            self.assertNotIn('member-secret',json.dumps(platforms.listing(self.user)))
            self.assertEqual(platforms.listing(self.other),[])
            before=network.call_count
            for args in [dict(id=private_id,base_url='https://different.example',api_key=''),
                         dict(base_url=self.base,api_key='secret-file:'+'0'*64)]:
                with self.assertRaises(ValueError):
                    platforms.operate(self.user,self.user,'save',args)
            with self.assertRaises(ValueError):
                platforms.operate(self.other,self.other,'test',{'id':private_id})
            self.assertEqual(network.call_count,before)
        with patch.object(adapters,'request_json',return_value={'data':[{'id':'chat-12'},{'id':'chat-3'}]}):
            platforms.operate(self.user,self.user,'sync',{'id':private_id})
        with patch.object(adapters,'request_json',side_effect=urllib.error.HTTPError(self.base,401,'no',{},None)):
            with self.assertRaisesRegex(ValueError,'拒绝'):
                platforms.operate(self.user,self.user,'sync',{'id':private_id})
        self.assertEqual(platforms.listing(self.user)[0]['suggested']['text'],'chat-12')
        with spending.scope(self.user):
            self.assertEqual(adapters.candidates('create')[0][2],'chat-12')
            self.assertEqual(adapters.candidates('remake_video')[0][0],global_id)
        self.assertIsNone(platforms.reservation('model:'+private_id+'/chat-12',self.other))
        with spending.scope(self.admin,paid=True):
            reservation=spending.reserve('model:'+global_id+'/chat-1',{'messages':[{'content':'ok'}],'max_tokens':32})
            self.assertTrue(reservation)
        with database.db() as c:
            ref=c.execute('SELECT api_key FROM personal_model_platforms WHERE id=?',(private_id,)).fetchone()[0]
        platforms.operate(self.user,self.user,'remove',{'id':private_id})
        with self.assertRaises(ValueError):
            secret_store.read(ref)

    def test_pagination_pricing_permissions_and_preferred_platform(self):
        def reply(url,key,timeout):
            if url.endswith('/models'):
                return {'data':[{'id':'first','pricing':{'prompt':'0.0000005','completion':'0.0000015'}}],
                        'has_more':True,'last_id':'first'}
            self.assertTrue(url.endswith('/models?after=first'))
            return {'data':[{'id':'deployment','architecture':{'input_modalities':['image','text'],'output_modalities':['text']}}]}
        with patch.object(adapters,'request_json',side_effect=reply):
            first=platforms.operate(None,self.admin,'save',{'api_key':'key','base_url':self.base})['id']
            second=platforms.operate(None,self.admin,'save',{'api_key':'another','base_url':'https://second.example/v1'})['id']
            platforms.operate(None,self.admin,'prefer',{'id':second})
            self.assertEqual(adapters.candidates('remake_vision')[0][0],second)
            price=platforms.reservation('model:'+first+'/first',self.admin)
            self.assertEqual((price['input_per_million'],price['output_per_million']),(500000,1500000))
            platforms.operate(None,self.admin,'toggle',{'id':second})
            self.assertEqual(adapters.candidates('remake_vision')[0][0],first)
        for response in ({'data':[],'next':'https://other.example/models?page=2'},{'error':'unexpected'}):
            with patch.object(adapters,'request_json',return_value=response) as get:
                with self.assertRaises(ValueError):
                    model_catalog.discover(self.base,'secret')
                self.assertEqual(get.call_count,1)
        self.assertEqual(model_catalog.endpoint('api.deepseek.com'),'https://api.deepseek.com/v1')
        self.assertEqual(model_catalog.endpoint('https://ark.cn-beijing.volces.com'),'https://ark.cn-beijing.volces.com/api/v3')

    def test_catalog_quota_is_scoped_counts_bytes_and_rolls_back_failed_sync(self):
        def save(owner, key):
            return platforms.operate(owner, owner or self.admin, 'save', {'base_url': self.base, 'api_key': key})['id']
        with patch.object(adapters, 'request_json', return_value={'data': ['模型一']}) as network:
            shared = save(None, 'shared-key')
            private = save(self.user, 'user-key')
            with database.db() as c:
                size = c.execute('SELECT length(CAST(models AS BLOB)) FROM platform_catalogs WHERE provider_id=?',
                                 (private,)).fetchone()[0]
                self.assertEqual(resource_limits.usage(c, self.user), size)
                self.assertEqual(resource_limits.usage(c, self.other), 0)
                self.assertEqual(resource_limits.usage(c), size * 2)
            with patch.dict(os.environ, {'DAOLOOK_USER_STORAGE_BYTES': str(size)}):
                platforms.operate(self.user, self.user, 'sync', {'id': private})
                files = set(secret_store.directory().iterdir())
                network.return_value = {'data': ['模型一', '模型二']}
                with self.assertRaisesRegex(ValueError, '账号资料存储'):
                    platforms.operate(self.user, self.user, 'save', {'id': private, 'api_key': 'replacement-key'})
                self.assertEqual(set(secret_store.directory().iterdir()), files)
                self.assertEqual([m['id'] for m in platforms.listing(self.user)[0]['models']], ['模型一'])
                with spending.scope(self.user):
                    self.assertEqual(platforms.runtime(private)['api_key'], 'user-key')
                platforms.operate(None, self.admin, 'sync', {'id': shared})
            with database.db() as c:
                total = resource_limits.usage(c)
            with patch.dict(os.environ, {'DAOLOOK_TOTAL_STORAGE_BYTES': str(total)}):
                with self.assertRaisesRegex(ValueError, '服务存储'):
                    save(self.other, 'other-key')
                self.assertEqual(platforms.listing(self.other), [])

    def test_ark_modalities_and_public_dns_resolution(self):
        info={'id':'deployment-42','domain':'VLM','modalities':{'input_modalities':['Text','Image'],'output_modalities':['Text']}}
        self.assertEqual(model_catalog.clean(info)['roles'],['text','vision'])
        self.assertEqual(model_catalog.clean(dict(info,domain='Embedding'))['roles'],[])
        self.assertEqual(model_catalog.clean({'id':'ep-42','name':'Doubao-Seedream-4.5','domain':'ImageGeneration'})['roles'],['image','wardrobe'])
        self.assertEqual(model_catalog.clean(dict(info,status='Retired'))['roles'],[])
        pages=[{'data':[{'id':'claude-sonnet'}],'has_more':True,'last_id':'m1'}, {'data':[]}]
        with patch.object(adapters,'request_json',side_effect=pages) as get:
            model_catalog.discover('https://api.anthropic.com/v1','credential')
            self.assertEqual(get.call_args.args[0],'https://api.anthropic.com/v1/models?after_id=m1')
        self.assertTrue(public_dns.synthetic('198.18.0.168'))
        self.assertTrue(public_dns.synthetic('::ffff:0:c612:a8'))
        self.assertFalse(public_dns.synthetic('10.1.2.3'))
        import ipaddress
        with patch.object(public_dns,'query',return_value=([ipaddress.ip_address('1.1.1.1')],0)):
            self.assertEqual(public_dns.public_answers('model.example',443,1)[0][-1],('1.1.1.1',443))
        with patch.object(public_dns,'query',side_effect=ValueError('reserved')):
            with self.assertRaises(ValueError):
                public_dns.public_answers('somewhere.example',443,1)

    def test_background_sync_includes_legacy_and_preserves_failed_catalog(self):
        with database.db() as c:
            c.execute('INSERT INTO model_providers VALUES (?,?,?,?,1)',('old','Old',self.base,secret_store.write('legacy')))
        with patch.object(adapters,'request_json',return_value={'data':['chat-1']}) as get:
            platforms.refresh_due()
            platforms.refresh_due()
            get.assert_called_once()
        def expire():
            with database.db() as c:
                c.execute("UPDATE platform_catalogs SET synced_at='2000-01-01'")
                c.execute("DELETE FROM platform_sync_attempts")
        expire()
        with patch.object(adapters,'request_json',side_effect=TimeoutError()):
            platforms.refresh_due()
        self.assertEqual(adapters.candidates('create')[0][2],'chat-1')
        expire()
        with patch.object(adapters,'request_json',return_value={'data':['chat-2']}):
            platforms.refresh_due()
        self.assertEqual(adapters.candidates('create')[0][2],'chat-2')
        expire()
        platforms.operate(None,self.admin,'toggle',{'id':'old'})
        with patch.object(adapters,'request_json') as get:
            platforms.refresh_due()
            get.assert_not_called()

    def test_admin_tikhub_two_fields_and_connection_check(self):
        handler=Mock()
        handler.send.side_effect=lambda value:value
        admin={'id':self.admin,'role':'admin'}
        url='https://api.tikhub.io'
        with self.assertRaises(app.Error) as unauthorized:
            app.Handler.admin(handler,'GET','/api/admin/platforms',{},dict(id=self.user,role='user'),{})
        self.assertEqual(unauthorized.exception.status,403)
        config=dict(base_url=url,api_key='source-only')
        app.Handler.admin(handler,'POST','/api/admin/config',{'tikhub':config},admin,{})
        self.assertIn('douyin_search',database.setting('tikhub')['endpoints'])
        with self.assertRaises(ValueError):
            app.Handler.admin(handler, 'POST', '/api/admin/config',
                              {'tikhub': {**config, 'endpoints': {'douyin_search': 'relative'}}}, admin, {})
        with patch.object(adapters,'request_json',return_value={'code':200,'data':{'email':'hidden'}}) as get:
            result=app.Handler.admin(handler,'POST','/api/admin/tikhub-test',{'base_url':url},admin,{})
            self.assertEqual(result,{'ok':True})
            get.assert_called_once_with(url+'/api/v1/tikhub/user/get_user_info','source-only',timeout=15)
            with self.assertRaises(app.Error):
                app.Handler.admin(handler,'POST','/api/admin/tikhub-test',{'base_url':self.base},admin,{})
            self.assertEqual(get.call_count,1)
