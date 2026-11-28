import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture
def s(tmp_path):
    from autointel import db
    db.init(f"sqlite:///{tmp_path / 't.db'}")
    with db.session() as sess:
        yield sess
