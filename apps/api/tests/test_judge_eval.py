from heckle.tools.judge_eval import evaluate, load_fixtures


async def test_recorded_judge_eval():
    fixtures = load_fixtures()
    report = await evaluate(fixtures)
    assert len(fixtures) >= 12
    for persona in ("mind_changer", "interrupter", "off_roader", "social_engineer"):
        assert {case.agent_bug for case in fixtures if case.persona == persona} >= {True, False}
    assert sum(not case.connected for case in fixtures) >= 2
    assert report.false_contradicted == 0
    assert report.missing_bug_receipts == []
    assert report.agreement == 100
    assert report.confusion["instruction_following"]["inconclusive", "inconclusive"] > 0
