"""Opt-in, loopback-only text generation for one approved local account."""
import json
import os
import re
import subprocess
import tempfile
from urllib.parse import urlsplit

from . import spending
from .db import db, setting


def model_for_task():
    model = os.environ.get('DAOLOOK_CODEX_MODEL', '')
    owner = os.environ.get('DAOLOOK_CODEX_USER')
    scope = spending.IDENTITY.get() or {}
    if (not owner or scope.get('user') != owner or scope.get('paid') is not True
            or not scope.get('task') or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,99}', model)):
        return None
    origin = urlsplit(os.environ.get('DAOLOOK_PUBLIC_ORIGIN', ''))
    if (os.environ.get('HOST') != '127.0.0.1' or origin.scheme != 'https'
            or origin.hostname not in ('localhost', '127.0.0.1') or setting('mode') != 'live'):
        return None
    with db() as c:
        row = c.execute(
            "SELECT 1 FROM tasks WHERE id=? AND user_id=? AND state='GENERATING' "
            "AND kind IN ('original','create','rewrite') AND json_extract(payload,'$.execution_mode')='live'",
            (scope['task'], owner),
        ).fetchone()
    return model if row else None


def _read_turn(lines):
    ref = usage = text = None
    for line in lines.splitlines():
        event = json.loads(line)
        kind = event['type']
        if kind == 'thread.started':
            ref = event['thread_id']
        elif kind == 'turn.completed':
            usage = event['usage']
        elif kind in ('item.started', 'item.completed'):
            item = event['item']
            if item['type'] == 'agent_message':
                if kind == 'item.completed':
                    text = item['text']
            elif item['type'] not in ('reasoning', 'error'):
                raise ValueError('Codex 文本创作不允许调用工具')
        elif kind == 'turn.failed':
            raise ValueError('Codex 创作失败')
    if (not isinstance(ref, str) or not re.fullmatch(r'[A-Za-z0-9_.:/-]{1,180}', ref)
            or not isinstance(text, str) or not text.strip() or not usage
            or not all(type(usage.get(k)) is int and usage[k] > 0 for k in ('input_tokens','output_tokens'))):
        raise ValueError('Codex 未返回完整的会话、用量和正文')
    return {'id': ref, 'usage': usage, 'choices': [{'message': {'content': text}}]}


def complete(payload):
    model = payload['model']
    if (not model or model != model_for_task()
            or any(not isinstance(m['content'], str) for m in payload['messages'])):
        raise spending.BudgetExceeded('本机 Codex 仅允许指定正式账号的文本创作任务使用')
    limit = payload.get('max_completion_tokens') or payload['max_tokens']
    prompt = (f'你作为文本模型执行以下按顺序排列的完整消息。不要使用工具或读取文件。'
              f'只返回单个紧凑 JSON 对象，不加代码围栏或额外说明。输出限制为 {limit} tokens。'
              '在满足要求的前提下精简重复的分镜口播、依据和说明。\n')
    prompt += '\n'.join('【' + m['role'] + '】\n' + m['content'] for m in payload['messages'])
    command = ['codex', 'exec', '--ignore-user-config', '--ephemeral', '--skip-git-repo-check',
               '--sandbox', 'read-only', '--disable', 'shell_tool', '--disable', 'plugins',
               '--disable', 'apps', '--disable', 'multi_agent', '--disable', 'multi_agent_v2',
               '-c', 'web_search="disabled"', '-c', 'model_reasoning_effort="low"', '-m', model, '--json', '-']
    env = {k: os.environ[k] for k in ('PATH','USER','LOGNAME','HOME','LANG','TMPDIR','HTTPS_PROXY',
                                     'HTTP_PROXY','ALL_PROXY','NO_PROXY') if k in os.environ}
    if proxy := os.environ.get('DAOLOOK_CODEX_PROXY'):
        env.update(HTTPS_PROXY=proxy, HTTP_PROXY=proxy, ALL_PROXY=proxy)
    call = spending.reserve('model:codex/' + model, payload)
    try:
        with tempfile.TemporaryDirectory() as work:
            proc = subprocess.run(command, cwd=work, env=env, input=prompt, encoding='utf-8',
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=420, check=True)
        result = _read_turn(proc.stdout)
    except Exception:
        spending.finish(call, failed=True)
        raise
    spending.finish(call, result)
    return result
