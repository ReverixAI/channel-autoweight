#!/usr/bin/env python3
import copy, datetime as dt, json, tempfile, unittest
from pathlib import Path
import rb8
import weight_sql as w


def make_row(cid, model, ct=200, use_time=6.0, ttft=2.5, rtype=2, err_class=None,
             rid='r1', tok='t1', created_at=1000, end_reason='stop', pt=100,
             stream_error_class=None, frt_v2=True, timing_measured=True, chunks=5, toolish=False):
    return {
        'id': hash((cid, model, rid, created_at, rtype)) & 0x7fffffff,
        'created_at': created_at, 'type': rtype, 'channel_id': cid, 'model_name': model,
        'use_time': use_time, 'is_stream': True, 'ct': ct, 'pt': pt,
        'rid': rid, 'has_rid': True, 'tok': tok, 'error_class': err_class,
        'ttft': ttft, 'end_reason': end_reason, 'stream_error_class': stream_error_class,
        'timing_measured': timing_measured, 'frt_v2': frt_v2, 'chunks': chunks, 'toolish': toolish,
    }


def make_policy():
    return json.loads((rb8.ROOT / 'policy.json').read_text())


class TestPerModelRB8(unittest.TestCase):
    def test_blackhole_isolated_to_single_model(self):
        policy = make_policy()
        cutoff = 5000
        abilities = [
            {'channel_id': 2, 'group': 'default', 'model': 'gpt-6.2-sol', 'enabled': True, 'weight': 30, 'priority': 10},
            {'channel_id': 73, 'group': 'default', 'model': 'gpt-6.2-sol', 'enabled': True, 'weight': 30, 'priority': 10},
            {'channel_id': 2, 'group': 'default', 'model': 'gpt-6.1-terra', 'enabled': True, 'weight': 30, 'priority': 10},
            {'channel_id': 73, 'group': 'default', 'model': 'gpt-6.1-terra', 'enabled': True, 'weight': 30, 'priority': 10},
        ]
        rows = []
        # #2 and #73 both fast and healthy on gpt-6.2-sol
        for i in range(45):
            rows.append(make_row(2, 'gpt-6.2-sol', ct=300, use_time=5.0, ttft=2.0, rid=f's2-{i}', tok=f't{i%5}', created_at=4000+i))
            rows.append(make_row(73, 'gpt-6.2-sol', ct=300, use_time=5.0, ttft=2.0, rid=f's73-{i}', tok=f't{i%5}', created_at=4000+i))
        # #73 is 100% 404 channel_fault blackhole on gpt-6.1-terra (only n=12, < 30!)
        for i in range(12):
            rows.append(make_row(73, 'gpt-6.1-terra', ct=0, use_time=1.0, ttft=None, rtype=5, err_class='channel', rid=f'bh-{i}', tok=f't{i%4}', created_at=4500+i))
        for i in range(40):
            rows.append(make_row(2, 'gpt-6.1-terra', ct=300, use_time=4.0, ttft=2.0, rid=f't2-{i}', tok=f't{i%5}', created_at=4000+i))

        drows = rb8.dedup(rows)
        ms, _ = rb8.metrics_per_ability(drows, cutoff, abilities)
        cur = {w.ability_key(a): a['weight'] for a in abilities}
        tgt, rev, _ = rb8.independent_per_model(ms, drows, cur, policy, cutoff)

        # #73 gpt-6.1-terra must fast-bleed -15 (30 -> 15) despite n=12 < 30
        self.assertEqual(tgt[(73, 'default', 'gpt-6.1-terra')], 15)
        self.assertTrue(rev['73|default|gpt-6.1-terra']['blackhole_triggered'])
        # #73 gpt-6.2-sol must NOT be dragged down by gpt-6.1-terra!
        self.assertGreaterEqual(tgt[(73, 'default', 'gpt-6.2-sol')], 30)
        self.assertFalse(rev['73|default|gpt-6.2-sol']['blackhole_triggered'])

    def test_upstream_empty_reply_penalty_vs_client_gone(self):
        policy = make_policy()
        cutoff = 5000
        abilities = [
            {'channel_id': 2, 'group': 'default', 'model': 'gpt-6.3-astra', 'enabled': True, 'weight': 30, 'priority': 10},
            {'channel_id': 23, 'group': 'default', 'model': 'gpt-6.3-astra', 'enabled': True, 'weight': 40, 'priority': 10},
        ]
        rows = []
        for i in range(60):
            rows.append(make_row(2, 'gpt-6.3-astra', ct=300, use_time=6.0, ttft=2.5, rid=f'a2-{i}', tok=f't{i%5}', created_at=4000+i))
            rows.append(make_row(23, 'gpt-6.3-astra', ct=300, use_time=6.0, ttft=2.5, rid=f'a23-{i}', tok=f't{i%5}', created_at=4000+i))
        # #23 has 6 non-client_gone silent empty replies (~9.1% -> severe empty cap30!)
        for i in range(6):
            rows.append(make_row(23, 'gpt-6.3-astra', ct=0, pt=500, use_time=50.0, ttft=None, end_reason='eof', chunks=0, rid=f'emp-{i}', tok=f't{i%3}', created_at=4600+i))
        # #2 has 6 client_gone empty replies -> MUST be exempted!
        for i in range(6):
            rows.append(make_row(2, 'gpt-6.3-astra', ct=0, pt=500, use_time=10.0, ttft=None, end_reason='client_gone', chunks=0, rid=f'cg-{i}', tok=f't{i%3}', created_at=4600+i))

        drows = rb8.dedup(rows)
        ms, _ = rb8.metrics_per_ability(drows, cutoff, abilities)
        self.assertEqual(ms[(2, 'default', 'gpt-6.3-astra')]['upstream_empty'], 0)
        self.assertEqual(ms[(23, 'default', 'gpt-6.3-astra')]['upstream_empty'], 6)
        cur = {w.ability_key(a): a['weight'] for a in abilities}
        tgt, rev, _ = rb8.independent_per_model(ms, drows, cur, policy, cutoff)
        self.assertLessEqual(tgt[(23, 'default', 'gpt-6.3-astra')], 30)
        self.assertLess(rev['23|default|gpt-6.3-astra']['low_tier_suppression']['empty_mult'], 1.0)
        self.assertEqual(rev['2|default|gpt-6.3-astra']['low_tier_suppression']['empty_mult'], 1.0)

    def test_dynamic_gmm_tier_suppression_per_model(self):
        policy = make_policy()
        cutoff = 5000
        abilities = [
            {'channel_id': 2, 'group': 'default', 'model': 'gpt-6.2-sol', 'enabled': True, 'weight': 30, 'priority': 10},
            {'channel_id': 23, 'group': 'default', 'model': 'gpt-6.2-sol', 'enabled': True, 'weight': 30, 'priority': 10},
            {'channel_id': 73, 'group': 'default', 'model': 'gpt-6.2-sol', 'enabled': True, 'weight': 30, 'priority': 10},
        ]
        rows = []
        for i in range(60):
            rows.append(make_row(2, 'gpt-6.2-sol', ct=300, use_time=4.0 + (i % 3) * 0.5, ttft=1.5 + (i % 3) * 0.2, rid=f'g2-{i}', tok=f't{i%5}', created_at=4000+i))
            rows.append(make_row(23, 'gpt-6.2-sol', ct=300, use_time=4.5 + (i % 3) * 0.5, ttft=1.8 + (i % 3) * 0.2, rid=f'g23-{i}', tok=f't{i%5}', created_at=4000+i))
            # #73 much slower
            rows.append(make_row(73, 'gpt-6.2-sol', ct=300, use_time=25.0 + (i % 5) * 3.0, ttft=12.0 + (i % 4) * 2.0, rid=f'g73-{i}', tok=f't{i%5}', created_at=4000+i))
        drows = rb8.dedup(rows)
        ms, _ = rb8.metrics_per_ability(drows, cutoff, abilities)
        cur = {w.ability_key(a): a['weight'] for a in abilities}
        tgt, rev, pools = rb8.independent_per_model(ms, drows, cur, policy, cutoff)
        self.assertEqual(pools['GPT:gpt-6.2-sol']['status'], 'active')
        self.assertLess(rev['73|default|gpt-6.2-sol']['low_tier_suppression']['suppression_mult'], 0.9)
        self.assertLess(tgt[(73, 'default', 'gpt-6.2-sol')], 30)
        self.assertGreater(tgt[(2, 'default', 'gpt-6.2-sol')], 30)

    def test_unknown_alone_does_not_block_increase_and_retry_does(self):
        policy = make_policy()
        cutoff = 5000
        abilities = [
            {'channel_id': 2, 'group': 'default', 'model': 'gpt-6-sol', 'enabled': True, 'weight': 20, 'priority': 10},
            {'channel_id': 23, 'group': 'default', 'model': 'gpt-6-sol', 'enabled': True, 'weight': 20, 'priority': 10},
        ]
        rows = []
        for i in range(50):
            rows.append(make_row(2, 'gpt-6-sol', ct=300, use_time=4.0, ttft=1.5, rid=f'u2-{i}', tok=f't{i%5}', created_at=4000+i))
            rows.append(make_row(23, 'gpt-6-sol', ct=300, use_time=4.0, ttft=1.5, rid=f'u23-{i}', tok=f't{i%5}', created_at=4000+i))
        # #2 has unknown type=5 errors -> must NOT block upward move
        for i in range(3):
            rows.append(make_row(2, 'gpt-6-sol', ct=0, use_time=1.0, ttft=None, rtype=5, err_class='unknown', rid=f'unk-{i}', tok='t1', created_at=4700+i))
        # #23 has a retry_not_original (same rid appears twice on #23) -> MUST block upward move
        rows.append(make_row(23, 'gpt-6-sol', ct=0, use_time=1.0, ttft=None, rtype=5, err_class='unknown', rid='u23-0', tok='t0', created_at=3999))

        drows = rb8.dedup(rows)
        ms, _ = rb8.metrics_per_ability(drows, cutoff, abilities)
        cur = {w.ability_key(a): a['weight'] for a in abilities}
        tgt, _, _ = rb8.independent_per_model(ms, drows, cur, policy, cutoff)
        self.assertGreater(tgt[(2, 'default', 'gpt-6-sol')], 20)
        self.assertEqual(tgt[(23, 'default', 'gpt-6-sol')], 20)

    def test_small_sample_and_single_channel_hold(self):
        policy = make_policy()
        cutoff = 5000
        abilities = [
            {'channel_id': 106, 'group': 'default', 'model': 'claude-opus-4-6', 'enabled': True, 'weight': 48, 'priority': 7},
            {'channel_id': 67, 'group': 'default', 'model': 'claude-sonnet-5', 'enabled': True, 'weight': 46, 'priority': 7},
            {'channel_id': 72, 'group': 'default', 'model': 'claude-sonnet-5', 'enabled': True, 'weight': 47, 'priority': 7},
        ]
        rows = [make_row(106, 'claude-opus-4-6', ct=300, use_time=5.0, ttft=2.0, rid=f'o-{i}', tok=f't{i%5}', created_at=4000+i) for i in range(40)]
        rows += [make_row(67, 'claude-sonnet-5', ct=300, use_time=5.0, ttft=2.0, rid=f's67-{i}', tok=f't{i%5}', created_at=4000+i) for i in range(10)]
        rows += [make_row(72, 'claude-sonnet-5', ct=300, use_time=20.0, ttft=8.0, rid=f's72-{i}', tok=f't{i%5}', created_at=4000+i) for i in range(10)]
        drows = rb8.dedup(rows)
        ms, _ = rb8.metrics_per_ability(drows, cutoff, abilities)
        cur = {w.ability_key(a): a['weight'] for a in abilities}
        tgt, _, _ = rb8.independent_per_model(ms, drows, cur, policy, cutoff)
        self.assertEqual(tgt, cur)

    def test_soft_caps_channel_and_model(self):
        cur = {
            (2, 'default', 'gpt-6.2-sol'): 36,
            (26, 'default', 'gpt-6.1-terra'): 40,
            (26, 'default', 'gpt-6.2-sol'): 40,
        }
        cfgs = [{
            'soft_caps': {'2': {'cap': 30, 'enabled': True}},
            'model_soft_caps': {'26|gpt-6.1-terra': {'cap': 15, 'enabled': True}},
        }]
        capped = rb8.apply_caps_per_model(cur, cfgs, 5000)
        self.assertEqual(capped[(2, 'default', 'gpt-6.2-sol')], 30)
        self.assertEqual(capped[(26, 'default', 'gpt-6.1-terra')], 15)
        self.assertEqual(capped[(26, 'default', 'gpt-6.2-sol')], 40)

    def test_prewrite_guard_sanitized_status(self):
        policy = make_policy()
        snap = json.loads(w.BASE.read_text())
        bad_snap = copy.deepcopy(snap)
        bad_snap['abilities'].pop()
        schema = {'custom_triggers': 0, 'weights': [{'table': 'channels', 'type': 'int8'}, {'table': 'abilities', 'type': 'int8'}]}
        with self.assertRaises(rb8.PrewriteGuardError) as ctx:
            rb8.check_prewrite_guards(bad_snap, schema, None, 'abc', policy)
        self.assertEqual(ctx.exception.category, 'scope_cardinality_drift')
        with tempfile.TemporaryDirectory() as td:
            info = rb8.record_prewrite_guard_failure(Path(td), 'apply', rb8.now(), ctx.exception)
            self.assertEqual(info['stage'], 'prewrite_guard')
            self.assertFalse(info['production_write_attempted'])
            raw = (Path(td) / 'status.json').read_text()
            self.assertNotIn(snap['database_identity']['system_identifier'], raw)

    def test_table_formatting(self):
        policy = make_policy()
        snap = json.loads(w.BASE.read_text())
        ms, s62 = rb8.metrics_per_ability([], 5000, snap['abilities'])
        txt = rb8.table_per_model(snap, snap, ms, s62, policy, {}, {})
        self.assertIn('## GPT（重点 Top 3 模型）', txt)
        self.assertIn('## CC（重点 Top 3 模型）', txt)
        self.assertIn('gpt-6.2-sol', txt)
        self.assertIn('claude-opus-5-5', txt)
        self.assertIn('缺测', txt)
        self.assertIn('小样本', txt)


    def test_20261227_error_classification_and_upstream_empty_client_exclusion(self):
        sql = rb8.export_sql()
        for pat in [
            "Model service returned HTTP 404",
            "Invalid prompt:",
            "Request payload is too large",
            "Unsupported request content or tool choice",
            "Request blocked.",
            "The audio input is too long",
            "ended without a confirmed result",
            "request could not be completed",
            "request blocked\\.",
            "the audio input is too long",
        ]:
            self.assertIn(pat, sql)

        abilities = [
            {'channel_id': 2, 'group': 'default', 'model': 'gpt-6.3-astra', 'enabled': True, 'weight': 40, 'priority': 10},
            {'channel_id': 26, 'group': 'default', 'model': 'gpt-6.3-astra', 'enabled': True, 'weight': 30, 'priority': 10},
        ]
        cutoff = 5000
        rows = rb8.dedup([
            # Client-blocked zero-ct stream row with pt>0 must classify as client and NOT count as upstream_empty
            make_row(2, 'gpt-6.3-astra', ct=0, pt=150, use_time=4.0, rtype=2, rid='cb1',
                     created_at=4900, end_reason='handler_stop', stream_error_class='client', chunks=0),
            # Upstream incomplete zero-ct stream row must classify as channel_fault
            make_row(26, 'gpt-6.3-astra', ct=0, pt=0, use_time=9.0, rtype=2, rid='uf1',
                     created_at=4950, end_reason='handler_stop', stream_error_class='channel', chunks=0),
            make_row(26, 'gpt-6.3-astra', ct=0, pt=0, use_time=8.0, rtype=2, rid='uf2',
                     created_at=4960, end_reason='eof', stream_error_class='channel', chunks=0),
        ])
        ms, _ = rb8.metrics_per_ability(rows, cutoff, abilities)
        m2 = ms[(2, 'default', 'gpt-6.3-astra')]
        self.assertEqual(m2['classes']['client'], 1)
        self.assertEqual(m2['upstream_empty'], 0)
        self.assertEqual(m2['faults'], 0)

        m26 = ms[(26, 'default', 'gpt-6.3-astra')]
        self.assertEqual(m26['classes']['channel_fault'], 2)
        self.assertEqual(m26['faults'], 2)
        self.assertEqual(m26['recent_faults'], 2)

        policy = make_policy()
        policy['profiles']['GPT'] = sorted(set(policy['profiles']['GPT']) | {26})  # fixture-only channel
        cur = {w.ability_key(a): a['weight'] for a in abilities}
        target, review, _ = rb8.independent_per_model(ms, rows, cur, policy, cutoff)
        fs117 = review['26|default|gpt-6.3-astra']['fault_summary']
        self.assertEqual(fs117['faults'], 2)
        self.assertEqual(fs117['recent_faults'], 2)
        self.assertEqual(fs117['client'], 0)
        self.assertIn('channel-fault protection cap30 & no-increase', review['26|default|gpt-6.3-astra']['reasons'])
        self.assertEqual(target[(26, 'default', 'gpt-6.3-astra')], 30)

        fs2 = review['2|default|gpt-6.3-astra']['fault_summary']
        self.assertEqual(fs2['client'], 1)
        self.assertEqual(fs2['faults'], 0)


    def test_20261228_h2_internal_error_stream_ended_usage_limit_and_client_rules(self):
        sql = rb8.export_sql()
        for pat in [
            "content ILIKE '%stream error:%' AND content ILIKE '%INTERNAL_ERROR%'",
            "content ILIKE '%The response stream ended unexpectedly%'",
            "content ILIKE '%reached their codex usage limit%'",
            "content ILIKE '%等待首个输出超时%'",
            "content ILIKE '%each thinking block must contain thinking%'",
            "content ILIKE '%prompt is too long:%'",
            "content ILIKE '%array_above_max_length%'",
            "content ILIKE '%Encrypted context cannot be read%'",
            "content ILIKE '%Invalid JSON Schema in output format%'",
            "content ILIKE '%does not support assistant message prefill%'",
            "the response stream ended unexpectedly",
            "reached their codex usage limit",
            "等待首个输出超时",
            "stream error:.*internal_error",
            "each thinking block must contain thinking",
            "prompt is too long:",
            "array_above_max_length",
            "encrypted context cannot be read",
            "invalid json schema in output format",
            "does not support assistant message prefill",
        ]:
            self.assertIn(pat, sql)

        cutoff = 6000
        abilities = [
            {'channel_id': 114, 'group': 'default', 'model': 'claude-opus-5-6', 'enabled': True, 'weight': 15, 'priority': 7},
            {'channel_id': 116, 'group': 'default', 'model': 'gpt-6.3-astra', 'enabled': True, 'weight': 40, 'priority': 10},
            {'channel_id': 2, 'group': 'default', 'model': 'gpt-6.3-astra', 'enabled': True, 'weight': 46, 'priority': 10},
        ]
        rows = rb8.dedup([
            # #114 client malformed thinking block (type=5 -> client) must NOT fault
            make_row(114, 'claude-opus-5-6', ct=100, pt=50, use_time=3.0, rid='ok114', created_at=5800),
            make_row(114, 'claude-opus-5-6', ct=0, pt=0, use_time=1.0, rtype=5, rid='c114', created_at=5900, err_class='client'),
            # #116 upstream codex usage limit / stream ended unexpectedly (type=2 ct=0 -> channel) must trigger fault cap30
            make_row(116, 'gpt-6.3-astra', ct=100, pt=50, use_time=4.0, rid='ok116', created_at=5800),
            make_row(116, 'gpt-6.3-astra', ct=0, pt=0, use_time=6.0, rtype=2, rid='u116a', created_at=5910, end_reason='eof', stream_error_class='channel', chunks=0),
            make_row(116, 'gpt-6.3-astra', ct=0, pt=0, use_time=5.0, rtype=2, rid='u116b', created_at=5920, end_reason='handler_stop', stream_error_class='channel', chunks=0),
            # #2 healthy peer
            make_row(2, 'gpt-6.3-astra', ct=100, pt=50, use_time=4.0, rid='ok2', created_at=5800),
        ])
        ms, _ = rb8.metrics_per_ability(rows, cutoff, abilities)
        m114 = ms[(114, 'default', 'claude-opus-5-6')]
        self.assertEqual(m114['classes']['client'], 1)
        self.assertEqual(m114['faults'], 0)
        self.assertEqual(m114['upstream_empty'], 0)

        m116 = ms[(116, 'default', 'gpt-6.3-astra')]
        self.assertEqual(m116['classes']['channel_fault'], 2)
        self.assertEqual(m116['recent_faults'], 2)

        policy = make_policy()
        cur = {w.ability_key(a): a['weight'] for a in abilities}
        target, review, _ = rb8.independent_per_model(ms, rows, cur, policy, cutoff)
        self.assertIn('channel-fault protection cap30 & no-increase', review['116|default|gpt-6.3-astra']['reasons'])
        self.assertEqual(target[(116, 'default', 'gpt-6.3-astra')], 30)
        self.assertEqual(review['114|default|claude-opus-5-6']['fault_summary']['faults'], 0)
        self.assertEqual(review['114|default|claude-opus-5-6']['fault_summary']['client'], 1)

    def test_20261229_upstream_failed_no_response_and_audio_encrypted_client_rules(self):
        sql = rb8.export_sql()
        for pat in [
            "content ILIKE '%Request could not be completed%'",
            "content ILIKE '%ended without a confirmed result%'",
            "content ILIKE '%upstream produced no response%'",
            "content ILIKE '%upstream failed%'",
            "content ILIKE '%The combined audio input is too large%'",
            "content ILIKE '%This conversation is too large to send in one request%'",
            "content ILIKE '%The following tools cannot be used with reasoning.effort%'",
            """content ILIKE '%"thinking.type.disabled" is not supported for this model%'""",
            "content ILIKE '%Encrypted content could not be decrypted or parsed%'",
            "content ILIKE '%Upstream encrypted content error%'",
            "upstream produced no response|upstream failed",
            "the combined audio input is too large",
            "this conversation is too large to send in one request",
            r"the following tools cannot be used with reasoning\.effort",
            r'"thinking\.type\.disabled" is not supported for this model',
            "encrypted content could not be decrypted or parsed",
            "upstream encrypted content error",
        ]:
            self.assertIn(pat, sql)

        cutoff = 6000
        abilities = [
            {'channel_id': 2, 'group': 'default', 'model': 'gpt-6.3-astra', 'enabled': True, 'weight': 47, 'priority': 10},
            {'channel_id': 23, 'group': 'default', 'model': 'gpt-6.3-astra', 'enabled': True, 'weight': 45, 'priority': 10},
            {'channel_id': 26, 'group': 'default', 'model': 'gpt-6.3-astra', 'enabled': True, 'weight': 35, 'priority': 10},
        ]
        rows = rb8.dedup([
            # #2 client combined audio too large (type=2 ct=0 -> client) must NOT fault or count as upstream_empty
            make_row(2, 'gpt-6.3-astra', ct=100, pt=50, use_time=4.0, rid='ok2', created_at=5800),
            make_row(2, 'gpt-6.3-astra', ct=0, pt=50, use_time=21.0, rtype=2, rid='c2_audio', created_at=5900, end_reason='handler_stop', stream_error_class='client', chunks=0),
            # #23 upstream failed after 181s (type=2 ct=0 -> channel) must trigger channel_fault & cap30
            make_row(23, 'gpt-6.3-astra', ct=100, pt=50, use_time=4.0, rid='ok23', created_at=5800),
            make_row(23, 'gpt-6.3-astra', ct=0, pt=0, use_time=181.0, rtype=2, rid='u23_a', created_at=5910, end_reason='handler_stop', stream_error_class='channel', chunks=0),
            make_row(23, 'gpt-6.3-astra', ct=0, pt=0, use_time=181.0, rtype=2, rid='u23_b', created_at=5920, end_reason='handler_stop', stream_error_class='channel', chunks=0),
            # #26 type=5 upstream produced no response / ended without confirmed result -> channel_fault & cap30
            make_row(26, 'gpt-6.3-astra', ct=100, pt=50, use_time=4.0, rid='ok26', created_at=5800),
            make_row(26, 'gpt-6.3-astra', ct=0, pt=0, use_time=5.0, rtype=5, rid='u26_a', created_at=5910, err_class='channel'),
            make_row(26, 'gpt-6.3-astra', ct=0, pt=0, use_time=6.0, rtype=5, rid='u26_b', created_at=5920, err_class='channel'),
        ])
        ms, _ = rb8.metrics_per_ability(rows, cutoff, abilities)
        m2 = ms[(2, 'default', 'gpt-6.3-astra')]
        self.assertEqual(m2['classes']['client'], 1)
        self.assertEqual(m2['faults'], 0)
        self.assertEqual(m2['upstream_empty'], 0)

        m23 = ms[(23, 'default', 'gpt-6.3-astra')]
        self.assertEqual(m23['classes']['channel_fault'], 2)
        self.assertEqual(m23['recent_faults'], 2)

        m26 = ms[(26, 'default', 'gpt-6.3-astra')]
        self.assertEqual(m26['classes']['channel_fault'], 2)
        self.assertEqual(m26['recent_faults'], 2)

        policy = make_policy()
        policy['profiles']['GPT'] = sorted(set(policy['profiles']['GPT']) | {26})  # fixture-only channel
        cur = {w.ability_key(a): a['weight'] for a in abilities}
        target, review, _ = rb8.independent_per_model(ms, rows, cur, policy, cutoff)
        self.assertEqual(review['2|default|gpt-6.3-astra']['fault_summary']['faults'], 0)
        self.assertEqual(review['2|default|gpt-6.3-astra']['fault_summary']['client'], 1)
        self.assertIn('channel-fault protection cap30 & no-increase', review['23|default|gpt-6.3-astra']['reasons'])
        self.assertEqual(target[(23, 'default', 'gpt-6.3-astra')], 30)
        self.assertIn('channel-fault protection cap30 & no-increase', review['26|default|gpt-6.3-astra']['reasons'])
        self.assertEqual(target[(26, 'default', 'gpt-6.3-astra')], 30)

    def test_20261230_empty_end_error_eof_and_thinking_budget_content_policy_client_rules(self):
        sql = rb8.export_sql()
        for pat in [
            "content ILIKE '%does not support thinking.budget_tokens%'",
            "content ILIKE '%rejected this request under its content policy%'",
            "content ILIKE '%Encrypted content item_id did not match%'",
            "(content ILIKE '%The encrypted content%' AND content ILIKE '%could not be verified%')",
            "coalesce(btrim(oj->'stream_status'->>'end_error'),'') = '' AND coalesce(oj->'stream_status'->>'end_reason','') IN ('eof','scanner_error','upstream_progress_timeout')",
            r"does not support thinking\.budget_tokens",
            "rejected this request under its content policy",
            "the encrypted content.*could not be verified",
            "encrypted content item_id did not match",
        ]:
            self.assertIn(pat, sql)

        cutoff = 6000
        abilities = [
            {'channel_id': 67, 'group': 'default', 'model': 'claude-sonnet-5-6', 'enabled': True, 'weight': 46, 'priority': 7},
            {'channel_id': 73, 'group': 'default', 'model': 'gpt-6.3-astra', 'enabled': True, 'weight': 40, 'priority': 10},
            {'channel_id': 26, 'group': 'default', 'model': 'gpt-6.3-astra', 'enabled': True, 'weight': 38, 'priority': 10},
            {'channel_id': 2, 'group': 'default', 'model': 'gpt-6.3-astra', 'enabled': True, 'weight': 48, 'priority': 10},
        ]
        rows = rb8.dedup([
            # #67 client thinking.budget_tokens unsupported (type=5 -> client) must NOT fault
            make_row(67, 'claude-sonnet-5-6', ct=100, pt=50, use_time=3.0, rid='ok67', created_at=5800),
            make_row(67, 'claude-sonnet-5-6', ct=0, pt=0, use_time=1.0, rtype=5, rid='c67_bt', created_at=5900, err_class='client'),
            # #73 client content policy rejection (type=5 -> client) must NOT fault
            make_row(73, 'gpt-6.3-astra', ct=100, pt=50, use_time=4.0, rid='ok73', created_at=5800),
            make_row(73, 'gpt-6.3-astra', ct=0, pt=0, use_time=2.0, rtype=5, rid='c73_cp', created_at=5905, err_class='client'),
            # #26 silent stream EOF error with empty end_error & timing_measured=False (type=2 ct=0 -> channel) must trigger channel_fault & cap30,
            # while encrypted content item_id mismatch (type=2 ct=0 -> client) must stay client and NOT count as upstream_empty
            make_row(26, 'gpt-6.3-astra', ct=100, pt=50, use_time=4.0, rid='ok26', created_at=5800),
            make_row(26, 'gpt-6.3-astra', ct=0, pt=72049, use_time=51.0, rtype=2, rid='u26_eof1', created_at=5910, end_reason='eof', stream_error_class='channel', timing_measured=False, chunks=0),
            make_row(26, 'gpt-6.3-astra', ct=0, pt=73474, use_time=50.0, rtype=2, rid='u26_eof2', created_at=5920, end_reason='eof', stream_error_class='channel', timing_measured=False, chunks=0),
            make_row(26, 'gpt-6.3-astra', ct=0, pt=50, use_time=30.0, rtype=2, rid='c26_enc', created_at=5925, end_reason='handler_stop', stream_error_class='client', chunks=0),
            # #2 healthy peer
            make_row(2, 'gpt-6.3-astra', ct=100, pt=50, use_time=4.0, rid='ok2', created_at=5800),
        ])
        ms, _ = rb8.metrics_per_ability(rows, cutoff, abilities)
        m67 = ms[(67, 'default', 'claude-sonnet-5-6')]
        self.assertEqual(m67['classes']['client'], 1)
        self.assertEqual(m67['faults'], 0)
        self.assertEqual(m67['upstream_empty'], 0)

        m73 = ms[(73, 'default', 'gpt-6.3-astra')]
        self.assertEqual(m73['classes']['client'], 1)
        self.assertEqual(m73['faults'], 0)

        m26 = ms[(26, 'default', 'gpt-6.3-astra')]
        self.assertEqual(m26['classes']['channel_fault'], 2)
        self.assertEqual(m26['classes']['client'], 1)
        self.assertEqual(m26['recent_faults'], 2)
        self.assertEqual(m26['upstream_empty'], 2)

        policy = make_policy()
        policy['profiles']['GPT'] = sorted(set(policy['profiles']['GPT']) | {26})  # fixture-only channel
        cur = {w.ability_key(a): a['weight'] for a in abilities}
        target, review, _ = rb8.independent_per_model(ms, rows, cur, policy, cutoff)
        self.assertEqual(review['67|default|claude-sonnet-5-6']['fault_summary']['faults'], 0)
        self.assertEqual(review['67|default|claude-sonnet-5-6']['fault_summary']['client'], 1)
        self.assertEqual(review['73|default|gpt-6.3-astra']['fault_summary']['faults'], 0)
        self.assertEqual(review['73|default|gpt-6.3-astra']['fault_summary']['client'], 1)
        self.assertIn('channel-fault protection cap30 & no-increase', review['26|default|gpt-6.3-astra']['reasons'])
        self.assertEqual(target[(26, 'default', 'gpt-6.3-astra')], 30)

    def test_20261231_model_unavailable_channel_and_audio_tool_use_codex_bio_client_rules(self):
        sql = rb8.export_sql()
        for pat in [
            "content ~* 'model [^[:space:]]+ is unavailable'",
            "content ILIKE '%Audio input is not supported by this model%'",
            "content ILIKE '%input_audio is not supported on this conversion route%'",
            "content ILIKE '%`tool_use` ids were found without `tool_result` blocks immediately after%'",
            "content ILIKE '%User codex supports text, image, and file input%'",
            "content ILIKE '%Invalid response.create payload:%'",
            "content ILIKE '%flagged for possible biological risk%'",
            r"model [^\s]+ is unavailable",
            "audio input is not supported by this model",
            "input_audio is not supported on this conversion route",
            "`tool_use` ids were found without `tool_result` blocks immediately after",
            "user codex supports text, image, and file input",
            r"invalid response\.create payload:",
            "flagged for possible biological risk",
        ]:
            self.assertIn(pat, sql)

        cutoff = 6000
        abilities = [
            {'channel_id': 2, 'group': 'default', 'model': 'gpt-6.1-terra', 'enabled': True, 'weight': 48, 'priority': 10},
            {'channel_id': 26, 'group': 'default', 'model': 'gpt-6.1-terra', 'enabled': True, 'weight': 38, 'priority': 10},
            {'channel_id': 73, 'group': 'default', 'model': 'gpt-6.3-astra', 'enabled': True, 'weight': 42, 'priority': 10},
            {'channel_id': 114, 'group': 'default', 'model': 'claude-sonnet-5', 'enabled': True, 'weight': 20, 'priority': 7},
        ]
        rows = rb8.dedup([
            # #2 client unsupported audio input (type=5 -> client) must NOT fault
            make_row(2, 'gpt-6.1-terra', ct=100, pt=50, use_time=3.0, rid='ok2', created_at=5800),
            make_row(2, 'gpt-6.1-terra', ct=0, pt=0, use_time=0.5, rtype=5, rid='c2_audio', created_at=5900, err_class='client'),
            # #26 upstream model unavailable (type=5 -> channel) must trigger channel_fault & cap30
            make_row(26, 'gpt-6.1-terra', ct=100, pt=50, use_time=3.0, rid='ok26', created_at=5800),
            make_row(26, 'gpt-6.1-terra', ct=0, pt=0, use_time=0.5, rtype=5, rid='u26_unavail1', created_at=5910, err_class='channel'),
            make_row(26, 'gpt-6.1-terra', ct=0, pt=0, use_time=0.5, rtype=5, rid='u26_unavail2', created_at=5920, err_class='channel'),
            # #73 client codex unsupported content & invalid response.create payload (type=5 -> client) must NOT fault
            make_row(73, 'gpt-6.3-astra', ct=100, pt=50, use_time=4.0, rid='ok73', created_at=5800),
            make_row(73, 'gpt-6.3-astra', ct=0, pt=0, use_time=4.0, rtype=5, rid='c73_codex', created_at=5905, err_class='client'),
            make_row(73, 'gpt-6.3-astra', ct=0, pt=0, use_time=1.0, rtype=5, rid='c73_payload', created_at=5906, err_class='client'),
            # #114 client Anthropic tool_use without tool_result (type=5 -> client) must NOT fault
            make_row(114, 'claude-sonnet-5', ct=100, pt=50, use_time=3.0, rid='ok114', created_at=5800),
            make_row(114, 'claude-sonnet-5', ct=0, pt=0, use_time=1.0, rtype=5, rid='c114_tool', created_at=5908, err_class='client'),
        ])
        ms, _ = rb8.metrics_per_ability(rows, cutoff, abilities)
        self.assertEqual(ms[(2, 'default', 'gpt-6.1-terra')]['classes']['client'], 1)
        self.assertEqual(ms[(2, 'default', 'gpt-6.1-terra')]['faults'], 0)
        self.assertEqual(ms[(26, 'default', 'gpt-6.1-terra')]['classes']['channel_fault'], 2)
        self.assertEqual(ms[(26, 'default', 'gpt-6.1-terra')]['recent_faults'], 2)
        self.assertEqual(ms[(73, 'default', 'gpt-6.3-astra')]['classes']['client'], 2)
        self.assertEqual(ms[(73, 'default', 'gpt-6.3-astra')]['faults'], 0)
        self.assertEqual(ms[(114, 'default', 'claude-sonnet-5')]['classes']['client'], 1)
        self.assertEqual(ms[(114, 'default', 'claude-sonnet-5')]['faults'], 0)

        policy = make_policy()
        policy['profiles']['GPT'] = sorted(set(policy['profiles']['GPT']) | {26})
        cur = {w.ability_key(a): a['weight'] for a in abilities}
        target, review, _ = rb8.independent_per_model(ms, rows, cur, policy, cutoff)
        self.assertEqual(review['2|default|gpt-6.1-terra']['fault_summary']['faults'], 0)
        self.assertEqual(review['2|default|gpt-6.1-terra']['fault_summary']['client'], 1)
        self.assertIn('channel-fault protection cap30 & no-increase', review['26|default|gpt-6.1-terra']['reasons'])
        self.assertEqual(target[(26, 'default', 'gpt-6.1-terra')], 30)
        self.assertEqual(review['73|default|gpt-6.3-astra']['fault_summary']['faults'], 0)
        self.assertEqual(review['73|default|gpt-6.3-astra']['fault_summary']['client'], 2)
        self.assertEqual(review['114|default|claude-sonnet-5']['fault_summary']['faults'], 0)
        self.assertEqual(review['114|default|claude-sonnet-5']['fault_summary']['client'], 1)

    def test_20270101_upstream_error_nonstream_subsharing_channel_and_upstream_audio_prev_resp_client_rules(self):
        sql = rb8.export_sql()
        for pat in [
            "content ILIKE '%upstream_error%'",
            "content ILIKE '%当前分组不支持非流式请求%'",
            "content ILIKE '%reached their Subscription Sharing usage limit%'",
            "content ILIKE '%The current upstream does not support audio input for this model%'",
            "content ILIKE '%previous_response_id is not available for this user%'",
            "|upstream_error|",
            "|当前分组不支持非流式请求|",
            "|reached their subscription sharing usage limit)",
            "|the current upstream does not support audio input for this model|",
            "|previous_response_id is not available for this user)",
        ]:
            self.assertIn(pat, sql)

        cutoff = 6000
        abilities = [
            {'channel_id': 2, 'group': 'default', 'model': 'gpt-6.3-astra', 'enabled': True, 'weight': 48, 'priority': 10},
            {'channel_id': 23, 'group': 'default', 'model': 'gpt-6.3-astra', 'enabled': True, 'weight': 38, 'priority': 10},
            {'channel_id': 23, 'group': 'default', 'model': 'gpt-6.2-sol', 'enabled': True, 'weight': 36, 'priority': 10},
        ]
        rows = rb8.dedup([
            # #2 client unsupported audio input & previous_response_id mismatch (type=5 -> client) must NOT fault
            make_row(2, 'gpt-6.3-astra', ct=100, pt=50, use_time=3.0, rid='ok2', created_at=5800),
            make_row(2, 'gpt-6.3-astra', ct=0, pt=0, use_time=0.5, rtype=5, rid='c2_up_audio', created_at=5900, err_class='client'),
            make_row(2, 'gpt-6.3-astra', ct=0, pt=0, use_time=0.5, rtype=5, rid='c2_prev_resp', created_at=5905, err_class='client'),
            # #23 gpt-6.3-astra upstream_error (type=5 -> channel) + Subscription Sharing usage limit (type=2 ct=0 -> channel) must trigger cap30
            make_row(23, 'gpt-6.3-astra', ct=100, pt=50, use_time=3.0, rid='ok23a', created_at=5800),
            make_row(23, 'gpt-6.3-astra', ct=0, pt=0, use_time=0.5, rtype=5, rid='u23_up_err', created_at=5910, err_class='channel'),
            make_row(23, 'gpt-6.3-astra', ct=0, pt=50, use_time=2.0, rtype=2, rid='u23_subshare', created_at=5920, stream_error_class='channel', end_reason='eof'),
            # #23 gpt-6.2-sol 当前分组不支持非流式请求 (type=5 -> channel) must count as channel_fault
            make_row(23, 'gpt-6.2-sol', ct=100, pt=50, use_time=3.0, rid='ok23s', created_at=5800),
            make_row(23, 'gpt-6.2-sol', ct=0, pt=0, use_time=0.5, rtype=5, rid='u23_nonstream1', created_at=5915, err_class='channel'),
            make_row(23, 'gpt-6.2-sol', ct=0, pt=0, use_time=0.5, rtype=5, rid='u23_nonstream2', created_at=5925, err_class='channel'),
        ])
        ms, _ = rb8.metrics_per_ability(rows, cutoff, abilities)
        self.assertEqual(ms[(2, 'default', 'gpt-6.3-astra')]['classes']['client'], 2)
        self.assertEqual(ms[(2, 'default', 'gpt-6.3-astra')]['faults'], 0)
        self.assertEqual(ms[(23, 'default', 'gpt-6.3-astra')]['classes']['channel_fault'], 2)
        self.assertEqual(ms[(23, 'default', 'gpt-6.3-astra')]['recent_faults'], 2)
        self.assertEqual(ms[(23, 'default', 'gpt-6.2-sol')]['classes']['channel_fault'], 2)
        self.assertEqual(ms[(23, 'default', 'gpt-6.2-sol')]['recent_faults'], 2)

        policy = make_policy()
        cur = {w.ability_key(a): a['weight'] for a in abilities}
        target, review, _ = rb8.independent_per_model(ms, rows, cur, policy, cutoff)
        self.assertEqual(review['2|default|gpt-6.3-astra']['fault_summary']['faults'], 0)
        self.assertEqual(review['2|default|gpt-6.3-astra']['fault_summary']['client'], 2)
        self.assertIn('channel-fault protection cap30 & no-increase', review['23|default|gpt-6.3-astra']['reasons'])
        self.assertEqual(target[(23, 'default', 'gpt-6.3-astra')], 30)
        self.assertIn('channel-fault protection cap30 & no-increase', review['23|default|gpt-6.2-sol']['reasons'])
        self.assertEqual(target[(23, 'default', 'gpt-6.2-sol')], 30)

    def test_20270102_slow_http400_invalid_request_channel_and_system_prompt_client_rules(self):
        sql = rb8.export_sql()
        for pat in [
            "use_time >= 30 AND content ILIKE '%Invalid request (HTTP 400)%' AND content ILIKE '%No specific invalid field was provided%'",
            "use_time >= 30 AND content ILIKE '%Invalid request parameters, please check the request body and try again%'",
            "content ILIKE '%use the top-level ''system'' parameter for the initial system prompt%'",
            r"invalid request \(http 400\).*no specific invalid field was provided|invalid request parameters, please check the request body and try again",
            "use the top-level ''system'' parameter for the initial system prompt' THEN 'client'",
        ]:
            self.assertIn(pat, sql)

        cutoff = 6000
        abilities = [
            {'channel_id': 113, 'group': 'default', 'model': 'gpt-6.1-terra', 'enabled': True, 'weight': 36, 'priority': 10},
            {'channel_id': 2, 'group': 'default', 'model': 'gpt-6.1-terra', 'enabled': True, 'weight': 48, 'priority': 10},
            {'channel_id': 67, 'group': 'default', 'model': 'claude-sonnet-5-6', 'enabled': True, 'weight': 42, 'priority': 7},
        ]
        rows = rb8.dedup([
            # #113 slow (>=30s) generic HTTP 400 Invalid request & Invalid request parameters -> channel_fault & cap30
            make_row(113, 'gpt-6.1-terra', ct=100, pt=50, use_time=4.0, rid='ok113', created_at=5800),
            make_row(113, 'gpt-6.1-terra', ct=0, pt=0, use_time=68.0, rtype=5, rid='u113_http400_1', created_at=5910, err_class='channel'),
            make_row(113, 'gpt-6.1-terra', ct=0, pt=0, use_time=74.0, rtype=5, rid='u113_http400_2', created_at=5920, err_class='channel'),
            # #2 healthy peer
            make_row(2, 'gpt-6.1-terra', ct=100, pt=50, use_time=3.0, rid='ok2', created_at=5800),
            # #67 client Anthropic top-level system parameter error (type=5 -> client) must NOT fault
            make_row(67, 'claude-sonnet-5-6', ct=100, pt=50, use_time=3.0, rid='ok67', created_at=5800),
            make_row(67, 'claude-sonnet-5-6', ct=0, pt=0, use_time=2.0, rtype=5, rid='c67_sys', created_at=5915, err_class='client'),
        ])
        ms, _ = rb8.metrics_per_ability(rows, cutoff, abilities)
        self.assertEqual(ms[(113, 'default', 'gpt-6.1-terra')]['classes']['channel_fault'], 2)
        self.assertEqual(ms[(113, 'default', 'gpt-6.1-terra')]['recent_faults'], 2)
        self.assertEqual(ms[(67, 'default', 'claude-sonnet-5-6')]['classes']['client'], 1)
        self.assertEqual(ms[(67, 'default', 'claude-sonnet-5-6')]['faults'], 0)

        policy = make_policy()
        policy['profiles']['GPT'] = sorted(set(policy['profiles']['GPT']) | {113})
        cur = {w.ability_key(a): a['weight'] for a in abilities}
        target, review, _ = rb8.independent_per_model(ms, rows, cur, policy, cutoff)
        self.assertIn('channel-fault protection cap30 & no-increase', review['113|default|gpt-6.1-terra']['reasons'])
        self.assertEqual(target[(113, 'default', 'gpt-6.1-terra')], 30)
        self.assertEqual(review['67|default|claude-sonnet-5-6']['fault_summary']['faults'], 0)
        self.assertEqual(review['67|default|claude-sonnet-5-6']['fault_summary']['client'], 1)

if __name__ == '__main__':
    unittest.main(verbosity=2)
