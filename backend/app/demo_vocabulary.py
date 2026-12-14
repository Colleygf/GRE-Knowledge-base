"""Project-authored educational examples, not an ETS list or dictionary extract."""
from uuid import UUID, uuid5


def vocabulary_id(key):
    return uuid5(UUID('97fa72ba-9d4a-4a1e-81eb-230175dce840'), key)


WORDS = [
    ('light.weight', 'light', 'adjective', '重量轻的', '描述重量，不是光线。', 'The light bag was easy to carry.'),
    ('light.illumination', 'light', 'noun', '光；光线', '与形容词“轻的”属于不同义项。', 'Light entered through the window.'),
    ('heavy.weight', 'heavy', 'adjective', '重量大的；重的', '此处与light的重量义相反。', 'The heavy box required two people to lift it.'),
    ('brief.concise', 'brief', 'adjective', '简短的', '强调篇幅或持续时间短；此处讨论表达篇幅。', 'She gave a brief summary of the results.'),
    ('concise.expression', 'concise', 'adjective', '简明扼要的', '强调用较少的话清楚表达；与brief相近，但不总能互换。', 'His concise explanation covered every key point.'),
    ('stationary.fixed', 'stationary', 'adjective', '静止的；不动的', '与stationery拼写相近，但词性和含义不同。', 'The camera remained stationary during the experiment.'),
    ('stationery.materials', 'stationery', 'noun', '文具；信纸等书写用品', '注意词尾ery；不要与表示静止的stationary混淆。', 'The office ordered paper and other stationery.'),
    ('sanction.permission', 'sanction', 'noun', '正式批准；许可', '同一个词可以表示批准，也可以表示惩罚措施，需要根据上下文区分。', 'The project received official sanction from the committee.'),
    ('sanction.penalty', 'sanction', 'noun', '制裁；惩罚措施', '与“批准”义不同；复数sanctions常见于限制措施的语境。', 'The organization imposed sanctions for repeated violations.'),
]

RELATIONS = [('light.weight', 'heavy.weight', 'antonym'),
             ('brief.concise', 'concise.expression', 'synonym'),
             ('stationary.fixed', 'stationery.materials', 'confusable')]
