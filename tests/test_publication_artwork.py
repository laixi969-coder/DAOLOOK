"""A published post's metrics must follow its actual export, even after new exports."""
from unittest import TestCase
from tests import test_pack_studio as studio
from server import db


class PublicationArtworkTests(TestCase):
    setUp = studio.Studio.setUp
    tearDown = studio.Studio.tearDown
    post = studio.Studio.post
    call = studio.Studio.call
    allow = studio.Studio.allow
    export = studio.Studio.export

    def test_actual_export_bound_at_publication_only(self):
        self.allow()
        self.pack = self.call('view')
        self.assertTrue(self.export()['ok'])
        path = '/api/tracking/'+self.ident
        choices = path+'/exports?project_id='+self.p
        first = self.c.req(choices)[1]['versions'][0]['version']
        preview = choices + '&version=' + first
        for role in ['cover','detail','scene']:
            status, raw = self.c.req(preview+'&role='+role,raw=True)
            self.assertEqual(status,200)
            self.assertIn(b'<svg',raw)
            self.assertNotIn(b'daolook-pack-photo',raw)
        form = dict(status='published',expected_revision=0,pack_version=first)
        self.assertEqual(self.post(path,{**form,'pack_version':'b'*64})[0],404)
        status, published = self.post(path,form)
        self.assertEqual(status,200,published)
        self.assertEqual(published['pack_version'],first)
        self.pack = self.call('update',role='cover',patch={'crop':'bottom','style':'portrait'})
        self.call('export',confirmed=True,digests=[p.get('digest','') for p in self.pack['pages']],files=['b'*64]*3)
        latest = self.c.req(choices)[1]['versions'][0]['version']
        self.assertNotEqual(first,latest)
        self.assertEqual(self.post('/api/results/'+self.ident,{'results':{'leads':0}})[0],200)
        self.assertEqual(self.post(path,{**form,'pack_version':latest})[0],409)
        with db.db() as c:
            links=c.execute("SELECT version FROM pack_events WHERE creation_id=? AND kind='feedback'",(self.ident,))
            self.assertEqual([r[0] for r in links],[first])
        self.allow('revoked')
        self.assertEqual(self.c.req(preview,raw=True)[0],409)

    def test_no_implicit_link_to_latest_export(self):
        self.allow()
        self.pack = self.call('view')
        self.assertTrue(self.export()['ok'])
        for choice in ('none','unknown'):
            status, response = self.post('/api/tracking/'+self.ident,dict(status='published',pack_version=choice))
            self.assertEqual(status,200,response)
            self.assertEqual(response['pack_version'],choice)
            self.post('/api/results/'+self.ident,{'results':{'views':1}})
        with db.db() as c:
            self.assertFalse(c.execute("SELECT 1 FROM pack_events WHERE creation_id=? AND kind='feedback'",(self.ident,)).fetchone())
