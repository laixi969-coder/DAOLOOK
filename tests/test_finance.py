"""Cash-basis operations, source attribution and statement reconciliation."""
import csv
import io
import unittest
import sqlite3

from server import finance


def statement(*rows):
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(finance.HEADERS)
    w.writerows(rows)
    return f.getvalue()


class FinanceTests(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:')
        self.addCleanup(self.c.close)
        self.c.row_factory = sqlite3.Row
        self.c.executescript("""
            CREATE TABLE users(id TEXT PRIMARY KEY,email TEXT);
            CREATE TABLE projects(id TEXT PRIMARY KEY,user_id TEXT,name TEXT);
            CREATE TABLE tasks(id TEXT PRIMARY KEY,project_id TEXT,kind TEXT);
            CREATE TABLE external_calls(id TEXT PRIMARY KEY,user_id TEXT,task_id TEXT,operation TEXT,day TEXT,
                reserved INTEGER,state TEXT,input_tokens INTEGER,output_tokens INTEGER,created_at TEXT);
            CREATE TABLE model_call_rates(call_id TEXT PRIMARY KEY,input_rate INTEGER,output_rate INTEGER,fixed_fee INTEGER);
            CREATE TABLE audit_events(id,actor_id,action,target,details,request_id,created_at);
            INSERT INTO users VALUES ('u','a@example.test'),('v','b@example.test');
            INSERT INTO projects VALUES ('p','u','同名项目'),('q','v','同名项目');
            INSERT INTO tasks VALUES ('t','p','original'),('t2','q','cover');
            INSERT INTO external_calls VALUES ('c','u','t','model:main/a','2025-02-04',5000,'responded',100,200,'2025-02-04'),
                ('other','v','t2','image:main/b','2025-02-05',5000,'responded',NULL,NULL,'2025-02-05');
            INSERT INTO model_call_rates VALUES ('c',1000000,2000000,0);
        """)
        finance.initialize(self.c)
        self.c.execute("INSERT INTO provider_call_refs VALUES ('c','req-abc')")
        self.c.commit()
        self.bounds = ('2025-02-01','2025-03-01')
        self.receipt = ['收款','pay','R1','2025-02-01','a@example.test','团队版','CNY','100','0.14','','','']
        self.refund = ['退款','pay','F1','2025-02-06','','','CNY','20','0.15','R1','','']
        self.bill = ['模型账单','vendor','B1/1','2025-02-04','','团队版','USD','0.001','','','','req-abc']

    def ingest(self,*rows,preview=False):
        with self.c:
            self.c.execute('BEGIN IMMEDIATE')
            return finance.import_statement(self.c,statement(*rows),preview,'admin','request')

    def test_preview_atomic_replay_and_refund_limits(self):
        result=self.ingest(self.refund,self.receipt,self.bill,preview=True)
        self.assertEqual((result['added'],result['booked']['refunds']),(3,3000000))
        self.assertEqual(self.c.execute('SELECT count(*) FROM finance_entries').fetchone()[0],0)
        self.ingest(self.refund,self.receipt,self.bill)
        self.assertEqual(self.ingest(self.refund,self.receipt,self.bill)['duplicate'],3)
        another=self.refund.copy()
        another[2],another[7]='F2','81'
        addition=self.receipt.copy()
        addition[2]='R2'
        with self.assertRaisesRegex(ValueError,'超过'):
            self.ingest(addition,another)
        self.assertEqual(self.c.execute('SELECT count(*) FROM finance_entries').fetchone()[0],3)
        for col,value in ((7,'90'),(6,'EUR'),(4,'b@example.test'),(5,'个人版')):
            bad=self.receipt.copy()
            bad[col]=value
            with self.assertRaises(ValueError): self.ingest(bad)
        self.assertEqual(self.c.execute('SELECT count(*) FROM audit_events').fetchone()[0],1)

    def test_report_two_plans_and_two_charge_lines_per_call(self):
        credit=self.bill.copy()
        credit[2],credit[7]='B1/2','-0.0002'
        service=['其他账单','cdn','C1','2025-02-04','u','基础版','USD','1','','','','']
        second=self.receipt.copy()
        second[2],second[5:9]='R2',['基础版','USD','5','1']
        self.ingest(self.receipt,self.refund,self.bill,credit,second,service)
        report=finance.report(self.c,self.bounds)
        t=report['total']
        self.assertEqual((t['net'],t['cost'],t['gross'],t['margin']),(16000000,1000800,14999200,93.75))
        team=finance.report(self.c,self.bounds,'团队版')['customers']
        self.assertEqual([(r['id'],r['net'],r['cost']) for r in team],[('u',11000000,800)])
        self.assertIsNone(next(r for r in report['customers'] if r['id']=='v')['gross'])
        p=finance.project_comparison(self.c,self.bounds,'u')[0]
        self.assertEqual((p['actual'],p['estimated'],p['difference'],p['matched'],p['matched_delta']),(800,500,300,1,300))
        p=finance.project_comparison(self.c,self.bounds,'v')[0]
        self.assertIsNone(p['estimated'])
        self.assertIsNone(p['difference'])
        refunds=finance.entry_page(self.c,('2025-02-06','2025-02-07'),'u','refund',1)
        self.assertEqual(refunds['entries'][0]['original_amount'],100000000)
        self.assertEqual(refunds['entries'][0]['original_day'],'2025-02-01')
        self.assertEqual(refunds['entries'][0]['fx'],'0.15')
        self.assertEqual(finance.entry_page(self.c,self.bounds,'u','model_bill',1)['entries'][0]['provider_refs'],'req-abc')
        self.c.execute("DELETE FROM provider_call_refs WHERE call_id='c'")
        self.c.execute("DELETE FROM external_calls WHERE id='c'")
        self.c.commit()
        self.assertEqual(self.ingest(self.bill)['duplicate'],1)
        archived=finance.project_comparison(self.c,self.bounds,'u')[0]
        self.assertEqual((archived['calls'],archived['matched_delta']),(1,300))
        self.assertEqual(finance.entry_page(self.c,self.bounds,'u','model_bill',1)['entries'][0]['provider_refs'],'req-abc')

    def test_assigning_pending_bill_keeps_totals_and_rejects_cross_customer(self):
        pending=self.bill.copy()
        pending[5]=pending[11]=''
        self.ingest(pending)
        self.assertEqual(finance.report(self.c,self.bounds)['pending'],dict(customer=1,project=1,plan=1))
        self.assertEqual(finance.entry_page(self.c,self.bounds,'','',1,issues=True)['count'],1)
        self.assertEqual(self.ingest(self.bill)['assigned'],1)
        self.assertEqual(finance.report(self.c,self.bounds)['pending'],dict(customer=0,project=0,plan=0))
        self.assertEqual(finance.report(self.c,self.bounds)['total']['cost'],1000)
        bad=self.bill.copy()
        bad[4]='v'
        with self.assertRaisesRegex(ValueError,'冲突'): self.ingest(bad)
        self.assertEqual(self.ingest(pending)['duplicate'],1)
        self.assertEqual(finance.entry_page(self.c,self.bounds,'','',1,issues=True)['count'],0)

    def test_late_statement_resolves_archived_ref_and_counts_each_call_once(self):
        self.ingest(self.bill)
        calls_before = finance.report(self.c, self.bounds)['total']['calls']
        self.assertEqual(calls_before, 2)
        self.c.execute("DELETE FROM provider_call_refs WHERE call_id='c'")
        self.c.execute("DELETE FROM external_calls WHERE id='c'")
        self.c.commit()
        later = self.bill.copy()
        later[2], later[7] = 'B2/1', '0.002'
        self.assertEqual(self.ingest(later)['added'], 1)
        report = finance.report(self.c, self.bounds)
        self.assertEqual(report['total']['calls'], calls_before)
        self.assertEqual({r['id']:r['calls'] for r in report['customers']}, {'u':1, 'v':1})
        project, = finance.project_comparison(self.c, self.bounds, 'u')
        self.assertEqual((project['id'], project['actual'], project['calls'], project['matched']), ('p', 3000, 1, 1))

        self.c.execute("UPDATE external_calls SET day=? WHERE id='other'", (later[3],))
        self.c.execute("INSERT INTO provider_call_refs VALUES ('other','req-abc')")
        self.c.commit()
        later[2] = 'B3/1'
        with self.assertRaisesRegex(ValueError, '唯一匹配'):
            self.ingest(later)
        later[11] = 'c'
        self.assertEqual(self.ingest(later)['added'], 1)

    def test_project_bills_missing_estimates_zero_cost_and_zero_net(self):
        self.refund[7:9]=['100','0.14']
        self.bill[7],self.bill[10],self.bill[11]='0','p',''
        self.ingest(self.receipt,self.refund,self.bill)
        total=finance.report(self.c,self.bounds)['total']
        self.assertEqual((total['cost'],total['gross'],total['margin']),(0,0,None))
        project=finance.project_comparison(self.c,self.bounds,'u')[0]
        self.assertEqual(project['difference'],-500)
        self.assertIsNone(project['matched_delta'])
        self.c.execute("UPDATE model_call_rates SET call_id='old'")
        p=finance.project_comparison(self.c,self.bounds,'u')[0]
        self.assertIsNone(p['difference'])
        self.assertEqual(p['actual'],0)

    def test_direct_call_assigned_by_bill_uses_same_project_for_estimate_and_cost(self):
        self.c.execute("UPDATE external_calls SET task_id=NULL WHERE id='c'")
        self.c.commit()
        self.bill[10]='p'
        self.ingest(self.bill)
        p, = finance.project_comparison(self.c,self.bounds,'u')
        self.assertEqual((p['id'],p['estimated'],p['actual'],p['matched_delta']),('p',500,1000,500))
        self.c.execute("INSERT INTO projects VALUES ('other-p','u','同名项目')")
        self.c.commit()
        extra=self.bill.copy()
        extra[2],extra[10]='B-extra','other-p'
        with self.assertRaisesRegex(ValueError,'项目归属冲突'):
            self.ingest(extra)

    def test_small_negative_credit_fx_precision_invalid_csv_and_ambiguous_call(self):
        credit=self.bill.copy()
        credit[6:9]=['EUR','-0.000001','1.5']
        self.ingest(credit)
        self.assertEqual(finance.report(self.c,self.bounds)['total']['cost'],-2)
        for bad in ('', '类型,金额\n收款,10',statement(self.receipt+['extra'])):
            with self.assertRaises(ValueError): finance.parse_csv(bad)
        self.c.execute("INSERT INTO external_calls SELECT 'c2',user_id,task_id,operation,day,reserved,state,input_tokens,output_tokens,created_at FROM external_calls WHERE id='c'")
        self.c.execute("INSERT INTO provider_call_refs VALUES ('c2','req-abc')")
        self.c.commit()
        new_line=self.bill.copy()
        new_line[2]='B2/1'
        with self.assertRaisesRegex(ValueError,'唯一匹配'): self.ingest(new_line)
