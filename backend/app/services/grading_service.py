from app.core.errors import AppError


class GradingService:
    """Deterministic grading; answer keys never come from client input."""

    @staticmethod
    def validate_question(kind, options, answer):
        valid = (
            kind in ('TC', 'SE') and isinstance(options, list) and bool(options)
            and all(isinstance(group, list) and len(group) >= 2
                    and all(isinstance(word, str) and word.strip() for word in group) for group in options)
            and isinstance(answer, list) and all(type(index) is int for index in answer)
        )
        if valid and kind == 'TC':
            valid = (1 <= len(options) <= 3 and len(answer) == len(options)
                     and all(0 <= index < len(options[n]) for n, index in enumerate(answer)))
        elif valid:
            valid = (len(options) == 1 and len(answer) == 2 and len(set(answer)) == 2
                     and all(0 <= index < len(options[0]) for index in answer))
        if not valid:
            raise AppError('QUESTION_INVALID', '题目配置不完整，暂时无法作答', 409)

    @classmethod
    def grade(cls, kind, options, answer, selected):
        cls.validate_question(kind, options, answer)
        if kind == 'TC':
            if len(selected) != len(options) or any(
                    index < 0 or index >= len(options[n]) for n, index in enumerate(selected)):
                raise AppError('INVALID_SELECTION', 'TC每个空须选择一个有效答案', 422)
            return selected == answer, selected
        if len(selected) != 2 or len(set(selected)) != 2 or any(
                index < 0 or index >= len(options[0]) for index in selected):
            raise AppError('INVALID_SELECTION', 'SE须选择两个不同的有效选项', 422)
        normalized = sorted(selected)
        return normalized == sorted(answer), normalized
