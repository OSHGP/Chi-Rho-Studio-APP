"""Carry Bible diagnostics through workers while retaining their English text."""


class BibleMessage(str):
    def __new__(cls, key: str, template: str, **values):
        message = super().__new__(cls, template.format(**values))
        message.key = key
        message.template = template
        message.values = values
        return message

    def __getnewargs_ex__(self):
        return (self.key, self.template), self.values

    def localized(self, translator) -> str:
        return translator.tr(
            self.key,
            self.template,
            **{name: bible_message_text(translator, value) for name, value in self.values.items()},
        )


def bible_message_text(translator, value):
    """Translate structured messages and pass literal values through unchanged."""
    return value.localized(translator) if isinstance(value, BibleMessage) else value
