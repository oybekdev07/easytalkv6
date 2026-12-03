"""`.env` faylini o'qiydi (bo'lsa). Mavjud muhit o'zgaruvchilarini O'ZGARTIRMAYDI.
`.env.example` ni `.env` ga nusxalab, kerakli qatorlardagi `#` ni olib tashlang."""
import os

_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
if os.path.isfile(_path):
    with open(_path, encoding="utf-8") as _f:
        for _line in _f:
            _line = _line.strip()
            if not _line or _line.startswith("#") or "=" not in _line:
                continue
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))
