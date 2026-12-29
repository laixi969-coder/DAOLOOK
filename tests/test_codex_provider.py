"""Local Codex routing through an isolated ledger and a simulated CLI boundary."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import access, adapters, codex_provider, db, spending

MODEL = 'gpt-6-test'
OPERATION = 'model:codex/' + MODEL
PAYLOAD = {'model': MODEL, 'max_completion_tokens': 64,
           'messages': [{'role': 'user', 'content': '隔离测试'}]}


def response(text='{"ok":true}', ref='thread-test', extra=(), tokens=7):
    events = [
        {'type': 'thread.started', 'thread_id': ref},
        *extra,
        {'type': 'item.completed', 'item': {'type': 'agent_message', 'text': text}},
        {'type': 'turn.completed', 'usage': {'input_tokens': 11, 'output_tokens': tokens}},
    ]
    return subprocess.CompletedProcess([], 0, stdout='\n'.join(map(json.dumps, events)))


class CodexProviderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(db, 'DB_PATH', str(Path(temp.name) / 'data' / 'isolated.db')))
        self.enterContext(patch.dict(os.environ, {
            'HOME': temp.name, 'DAOLOOK_MODE': 'live', 'HOST': '127.0.0.1',
            'DAOLOOK_PUBLIC_ORIGIN': 'https://localhost:8743',
            'DAOLOOK_CODEX_MODEL': MODEL, 'DAOLOOK_CODEX_USER': 'owner',
            'DAOLOOK_EXTERNAL_PRICES': json.dumps({OPERATION: {
                'input_per_million': 1000000, 'output_per_million': 2000000}}),
            'OPENAI_API_KEY': 'do-not-forward', 'DAOLOOK_ADMIN_PASSWORD': 'do-not-forward',
        }, clear=True))
        self.cli = self.enterContext(patch.object(subprocess, 'run', return_value=response()))
        self.enterContext(patch.object(adapters, 'request_json', side_effect=AssertionError('unexpected HTTP')))
        db.init()
        with db.db() as c:
            c.execute("INSERT INTO users VALUES ('owner','owner@example.test',NULL,'user',?)", (db.now(),))
            access.create(c, 'owner', verified=True)
            c.execute("INSERT INTO tasks(id,user_id,kind,state,payload) VALUES "
                      "('job','owner','original','GENERATING',?)", (json.dumps({'execution_mode': 'live'}),))
            c.execute("INSERT INTO task_model_metrics(task_id,mode,metered) VALUES ('job','live',1)")
        self.enterContext(spending.scope('owner', 'job', paid=True))

    def rows(self, query):
        with db.db() as c:
            return [tuple(row) for row in c.execute(query)]

    def test_cli_isolated_and_usage_metered(self):
        data, model = adapters.model_json({'topic': '只经标准输入'}, {'ok': True}, '创意规则', 'create')
        self.assertEqual((data, model), ({'ok': True}, 'codex/' + MODEL))
        self.cli.assert_called_once()
        args, options = self.cli.call_args
        command = args[0]
        self.assertEqual(command[:2], ['codex', 'exec'])
        self.assertEqual(command[command.index('-m') + 1], MODEL)
        self.assertEqual(command[command.index('--sandbox') + 1], 'read-only')
        for flag in ('--ephemeral', '--ignore-user-config', 'web_search="disabled"'):
            self.assertIn(flag, command)
        disabled = {v for k, v in zip(command, command[1:]) if k == '--disable'}
        self.assertTrue({'shell_tool', 'plugins', 'apps', 'multi_agent', 'multi_agent_v2'} <= disabled)
        self.assertFalse(options.get('shell'))
        self.assertFalse(Path(options['cwd']).exists())
        self.assertNotIn('do-not-forward', str(options['env']))
        self.assertNotIn('只经标准输入', str(command))
        self.assertIn('只经标准输入', options['input'])
        self.assertIn('创意规则', options['input'])
        self.assertEqual(self.rows("SELECT user_id,task_id,operation,state,input_tokens,output_tokens,ref "
                                   "FROM external_calls e JOIN provider_call_refs r ON r.call_id=e.id"),
                         [('owner', 'job', OPERATION, 'responded', 11, 7, 'thread-test')])
        self.assertEqual(self.rows("SELECT calls,usage_calls,input_tokens,output_tokens,estimated FROM task_model_metrics"),
                         [(1, 1, 11, 7, 25)])

    def test_only_bound_paid_text_creation_on_loopback_is_eligible(self):
        for kind in ('analyze', 'transcribe', 'cover'):
            self.assertFalse(adapters.candidates(kind))
        self.assertFalse(adapters.candidates('create', image_input=True))
        for user, task, paid in [('other', 'job', True), ('owner', None, True), ('owner', 'wrong', True),
                                 ('owner', 'job', False), ('owner', 'job', None)]:
            with self.subTest(user=user, task=task, paid=paid), spending.scope(user, task, paid):
                self.assertFalse(adapters.candidates('create'))
        for key, value in [('HOST', '0.0.0.0'), ('DAOLOOK_PUBLIC_ORIGIN', 'https://outside.test'),
                           ('DAOLOOK_PUBLIC_ORIGIN', 'http://localhost'), ('DAOLOOK_CODEX_USER', ''),
                           ('DAOLOOK_CODEX_MODEL', '--other-flag')]:
            with self.subTest(key=key, value=value), patch.dict(os.environ, {key: value}):
                self.assertFalse(adapters.candidates('create'))
        for override in [{'model': 'different'}, {'messages': [{'role': 'user', 'content': []}]}]:
            with self.assertRaises(spending.BudgetExceeded):
                codex_provider.complete({**PAYLOAD, **override})
        self.cli.assert_not_called()

    def test_an_approved_user_cannot_run_a_foreign_task_or_a_demo_instance(self):
        with db.db() as c:
            c.execute("INSERT INTO users VALUES ('other','other@example.test',NULL,'user',?)", (db.now(),))
            c.execute("UPDATE tasks SET user_id='other'")
        with self.assertRaises(spending.BudgetExceeded):
            codex_provider.complete(PAYLOAD)
        with db.db() as c:
            c.execute("UPDATE tasks SET user_id='owner'")
            c.execute("UPDATE settings SET value=? WHERE key='mode'", (json.dumps('demo'),))
        with self.assertRaises(spending.BudgetExceeded):
            codex_provider.complete(PAYLOAD)
        self.cli.assert_not_called()

    def test_task_and_approval_are_rechecked_before_sending(self):
        self.assertTrue(adapters.candidates('create'))
        for field, value in [('state', 'CANCELLED'), ('kind', 'analysis'), ('payload', '{"execution_mode":"demo"}')]:
            with db.db() as c:
                old = c.execute(f'SELECT {field} FROM tasks').fetchone()[0]
                c.execute(f'UPDATE tasks SET {field}=?', (value,))
            with self.subTest(field=field), self.assertRaises(spending.BudgetExceeded):
                codex_provider.complete(PAYLOAD)
            with db.db() as c:
                c.execute(f'UPDATE tasks SET {field}=?', (old,))
        with db.db() as c:
            c.execute('DELETE FROM live_accounts')
        with self.assertRaises(spending.BudgetExceeded):
            codex_provider.complete(PAYLOAD)
        self.cli.assert_not_called()
        self.assertFalse(self.rows('SELECT id FROM external_calls'))

    def test_timeout_consumes_daily_reservation_without_fabricating_receipt(self):
        self.cli.side_effect = subprocess.TimeoutExpired('codex', 1)
        with self.assertRaises(subprocess.TimeoutExpired):
            codex_provider.complete(PAYLOAD)
        [(reserved, state, tokens)] = self.rows('SELECT reserved,state,input_tokens FROM external_calls')
        self.assertEqual((state, tokens), ('failed', None))
        self.assertGreater(reserved, 0)
        with patch.dict(os.environ, {'DAOLOOK_USER_DAILY_BUDGET_MICROUSD': str(reserved)}):
            with self.assertRaisesRegex(spending.BudgetExceeded, '今日'):
                codex_provider.complete(PAYLOAD)
        self.cli.assert_called_once()
        self.assertFalse(self.rows('SELECT ref FROM provider_call_refs'))

    def test_tool_events_and_incomplete_receipts_are_not_accepted(self):
        tool = {'type': 'item.completed', 'item': {'type': 'command_execution'}}
        invalid = [response(extra=[tool]), response(extra=[{**tool, 'type': 'item.started'}]),
                   response(extra=[{'type': 'turn.failed'}]), response(ref=''), response(ref='bad ref'),
                   response(text=''), response(tokens=0), response(tokens=True)]
        self.cli.side_effect = invalid
        for number in range(len(invalid)):
            with self.subTest(index=number), self.assertRaises(ValueError):
                codex_provider.complete(PAYLOAD)
        self.assertEqual(self.rows('SELECT state FROM external_calls'), [('failed',)] * len(invalid))
        self.assertFalse(self.rows('SELECT ref FROM provider_call_refs'))

    def test_structural_retry_keeps_both_receipts_and_usage(self):
        self.cli.side_effect = [response(text='invalid', ref='first'), response(ref='second')]
        data, _ = adapters.model_json({'topic': '点子'}, {'ok': True}, '格式规则', 'create')
        self.assertEqual(data, {'ok': True})
        self.assertEqual(self.rows('SELECT ref FROM provider_call_refs ORDER BY ref'), [('first',), ('second',)])
        self.assertEqual(self.rows('SELECT calls,retries,input_tokens,output_tokens FROM task_model_metrics'),
                         [(2, 1, 22, 14)])
