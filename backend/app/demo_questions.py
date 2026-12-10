"""Original demo questions, used only by the local seed command, never served as static assets."""
import uuid

DEMO_NAMESPACE = uuid.UUID('9a84b621-03e9-4204-a4aa-ce0152154a67')


def demo_id(name):
    return uuid.uuid5(DEMO_NAMESPACE, name)


QUESTIONS = [
    {'code': 'TC01', 'title': '构思与执行的反差', 'type': 'TC',
     'stem': 'Although the novel had an ingenious premise, its predictable plot made the execution seem ______.',
     'options': [['pedestrian', 'innovative', 'enigmatic', 'meticulous', 'audacious']],
     'answer': [0], 'explanation': 'Although提示反差；predictable plot说明情节可预测，因此对执行的评价是平庸的pedestrian，而非创新的innovative。'},
    {'code': 'TC02', 'title': '清楚表达的结果', 'type': 'TC',
     'stem': 'Because the instructor replaced technical jargon with familiar examples, her explanation was remarkably ______.',
     'options': [['opaque', 'lucid', 'digressive', 'ambiguous', 'tedious']],
     'answer': [1], 'explanation': '用熟悉的例子替代专业术语，说明解释变得清楚易懂，lucid符合因果关系；opaque表示晦涩。'},
    {'code': 'TC03', 'title': '简陋外观与实际能力', 'type': 'TC',
     'stem': 'Despite its ______ appearance, the instrument detected changes that more elaborate devices missed.',
     'options': [['ornate', 'intricate', 'rudimentary', 'flawless', 'ostentatious']],
     'answer': [2], 'explanation': 'Despite提示外观与性能存在反差。与elaborate对照，外观可用rudimentary表示简陋、初步。'},
    {'code': 'TC04', 'title': '否定范围与开放态度', 'type': 'TC',
     'stem': 'Far from being (i) ______, the critic readily revised her position when new evidence appeared; such (ii) ______ distinguished her from colleagues who never changed their views.',
     'options': [['dogmatic', 'concise', 'perceptive'], ['intransigence', 'open-mindedness', 'indifference']],
     'answer': [0, 1], 'explanation': 'Far from否定第一空的dogmatic；愿意根据新证据改变立场体现open-mindedness。两个空都正确才算答对。'},
    {'code': 'TC05', 'title': '有限证据与谨慎结论', 'type': 'TC',
     'stem': 'The evidence was too (i) ______ to justify certainty, so the team described its conclusion as (ii) ______ rather than definitive.',
     'options': [['conclusive', 'scant', 'overwhelming'], ['irrefutable', 'dogmatic', 'tentative']],
     'answer': [1, 2], 'explanation': 'too...to justify certainty说明证据不足，scant符合；rather than definitive说明结论是暂定的tentative。'},
    {'code': 'TC06', 'title': '展览布局的连贯性', 'type': 'TC',
     'stem': 'By arranging the artifacts in (i) ______ order, from the earliest to the latest, the curator reduced visitors\' (ii) ______ about the timeline and made the historical development more (iii) ______.',
     'options': [['random', 'chronological', 'alphabetical'], ['confusion', 'certainty', 'confidence'], ['opaque', 'fragmented', 'comprehensible']],
     'answer': [1, 0, 2], 'explanation': 'earliest to latest对应chronological；这种排列减少对时间线的confusion，使历史发展更容易理解，即comprehensible。三空须全部正确。'},
    {'code': 'SE01', 'title': '证据有限时的判断', 'type': 'SE',
     'stem': 'Given the small sample and lack of a control group, the researcher was ______ about drawing firm conclusions.',
     'options': [['circumspect', 'effusive', 'dogmatic', 'indifferent', 'wary', 'vindictive']],
     'answer': [0, 4], 'explanation': '小样本和缺少对照组支持谨慎下结论；circumspect和wary均符合，并使两个完整句子含义相近。'},
    {'code': 'SE02', 'title': '热度持续的时间', 'type': 'SE',
     'stem': 'Public enthusiasm for the announcement was ______: within a few days, attention had shifted elsewhere.',
     'options': [['enduring', 'ephemeral', 'pervasive', 'profound', 'intractable', 'transient']],
     'answer': [1, 5], 'explanation': 'within a few days和attention shifted说明热度短暂；ephemeral和transient都能表达这一时间特征。'},
    {'code': 'SE03', 'title': '面向初学者的指南', 'type': 'SE',
     'stem': 'Avoiding jargon and explaining each step with a simple example, the manual remained ______ even to readers new to the subject.',
     'options': [['opaque', 'lucid', 'digressive', 'clear', 'equivocal', 'cryptic']],
     'answer': [1, 3], 'explanation': '避免术语并逐步解释，使初学者也能读懂；lucid和clear表达清晰易懂。'},
    {'code': 'SE04', 'title': '拒绝妥协的谈判立场', 'type': 'SE',
     'stem': 'Rejecting every proposed compromise and refusing to alter her demands, the negotiator remained ______ throughout the talks.',
     'options': [['flexible', 'conciliatory', 'intransigent', 'indecisive', 'stubborn', 'compliant']],
     'answer': [2, 4], 'explanation': '拒绝所有妥协并坚持原要求，体现不让步的intransigent和固执的stubborn；其余词不符合所述行为。'},
]
