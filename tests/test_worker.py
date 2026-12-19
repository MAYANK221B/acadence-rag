import hashlib
from uuid import uuid4

import pytest

from acadence_rag.worker import snapshot


def test_snapshot(tmp_path):
    key = f"api-{uuid4()}.pdf"
    data = b"%PDF-test"
    (tmp_path / key).write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    dest = tmp_path / "copy.pdf"
    snapshot(tmp_path, key, digest, dest)
    assert dest.read_bytes() == data
    with pytest.raises(ValueError, match="digest"):
        snapshot(tmp_path, key, "a" * 64, dest)
    with pytest.raises(ValueError, match="key"):
        snapshot(tmp_path, "../" + key, digest, dest)
    (tmp_path / key).write_bytes(b"not pdf")
    with pytest.raises(ValueError, match="Invalid PDF"):
        snapshot(tmp_path, key, digest, dest)
