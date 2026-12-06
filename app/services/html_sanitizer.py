"""Allowlist HTML sanitiser for chatbot output.

Chatbot replies are HTML on purpose (lists, bold text) and are produced by an LLM and by code that
interpolates user-entered names. Everything outside a tiny allowlist is escaped or dropped, and no
attributes are ever kept, so a reply can format text but cannot run script or load anything.
"""
import json
from functools import wraps
from html import escape
from html.parser import HTMLParser

from flask import make_response

ALLOWED_TAGS = {'p', 'br', 'ul', 'ol', 'li', 'strong', 'b', 'em', 'i', 'code'}
VOID_TAGS = {'br'}
DROP_CONTENT_TAGS = {'script', 'style', 'iframe', 'object', 'embed', 'template', 'noscript'}


class _Sanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.open_tags = []
        self.drop_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in DROP_CONTENT_TAGS:
            self.drop_depth += 1
        elif not self.drop_depth and tag in ALLOWED_TAGS:
            self.out.append(f'<{tag}>')
            if tag not in VOID_TAGS:
                self.open_tags.append(tag)

    def handle_startendtag(self, tag, attrs):
        # <br/> style; self-closing script/iframe etc. carry no content to drop
        if not self.drop_depth and tag in VOID_TAGS:
            self.out.append(f'<{tag}>')

    def handle_endtag(self, tag):
        if tag in DROP_CONTENT_TAGS:
            self.drop_depth = max(0, self.drop_depth - 1)
        elif not self.drop_depth and tag in self.open_tags:
            while self.open_tags:
                top = self.open_tags.pop()
                self.out.append(f'</{top}>')
                if top == tag:
                    break

    def handle_data(self, data):
        if not self.drop_depth:
            self.out.append(escape(data, quote=False))

    def result(self):
        while self.open_tags:
            self.out.append(f'</{self.open_tags.pop()}>')
        return ''.join(self.out)


def sanitize_html(text):
    """Return `text` reduced to the allowlisted tags, with every attribute removed."""
    if not text:
        return ''
    parser = _Sanitizer()
    parser.feed(str(text))
    parser.close()
    return parser.result()


def sanitize_json_fields(*fields):
    """Route decorator: sanitise the given string fields of a JSON response body."""
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            response = make_response(view(*args, **kwargs))
            if response.mimetype == 'application/json':
                try:
                    payload = json.loads(response.get_data(as_text=True))
                except ValueError:
                    return response
                if isinstance(payload, dict):
                    for field in fields:
                        if isinstance(payload.get(field), str):
                            payload[field] = sanitize_html(payload[field])
                    response.set_data(json.dumps(payload))
            return response
        return wrapper
    return decorator
