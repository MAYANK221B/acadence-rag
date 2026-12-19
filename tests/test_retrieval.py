import os
from uuid import uuid4

import numpy as np
import pytest

from acadence_rag import db
from acadence_rag.retrieval.repository import nearest
from acadence_rag.retrieval.service import search


def test_invalid_search_before_model_load():
    with pytest.raises(ValueError, match="question"):
        search("  ", user_id=1, offering_id=1)
    with pytest.raises(ValueError, match="positive"):
        search("test", user_id=1, offering_id=1, top_k=0)
    with pytest.raises(ValueError, match="similarity"):
        search("test", user_id=1, offering_id=1, min_similarity=1.1)


@pytest.mark.skipif(not os.getenv("ACADENCE_DATABASE_URL"), reason="Postgres required")
def test_rank_visible_chunks_only():
    with db.connect() as c, c.transaction(force_rollback=True):
        assert c.execute("SELECT current_database()").fetchone() == ("acadence_db",)
        tag = uuid4().hex[:24]
        uid = c.execute(
            """INSERT INTO public.users(full_name,email,password_hash,account_status,created_at,updated_at)
               VALUES ('test',%s,'unused','ACTIVE',now(),now()) RETURNING user_id""",
            (tag + "@example.test",),
        ).fetchone()[0]
        course = c.execute(
            """INSERT INTO public.courses(course_code,course_name,created_at,updated_at)
               VALUES (%s,'test',now(),now()) RETURNING course_id""",
            (tag,),
        ).fetchone()[0]
        offering = c.execute(
            """INSERT INTO public.course_offerings(course_id,semester,year,section)
               VALUES (%s,'FALL',2026,'A') RETURNING offering_id""",
            (course,),
        ).fetchone()[0]
        c.execute(
            """INSERT INTO public.course_memberships(user_id,offering_id,role,joined_at)
                     VALUES (%s,%s,'STUDENT',now())""",
            (uid, offering),
        )
        query = np.zeros(384, dtype=np.float32)
        query[0] = 1

        def add(visibility, x, y, status="READY"):
            rid = c.execute(
                """INSERT INTO public.resources(offering_id,title,visibility,processing_status)
                   VALUES (%s,'Notes',%s,%s) RETURNING resource_id""",
                (offering, visibility, status),
            ).fetchone()[0]
            vector = query.copy()
            vector[:2] = x, y
            c.execute(
                """INSERT INTO public.document_chunks(chunk_id,resource_id,offering_id,
                   chunk_index,subchunk_index,content_type,text,headings,page_numbers,
                   source_refs,processing_status,embedding)
                   VALUES (%s,%s,%s,0,0,'text','example','{Heading}','{3}',
                           '{ref}','embedded',%s)""",
                (f"{rid}:0", rid, offering, vector),
            )
            return rid

        def results(k=5):
            return nearest(c, query, user_id=uid, offering_id=offering, top_k=k)

        private = add("RESTRICTED", 1, 0)
        staff = add("STAFF_ONLY", 4, 3)
        add("COURSE", 1, 0, "FAILED")
        low = add("COURSE", 0, 1)
        high = add("COURSE", 3, 4)
        assert [h.resource_id for h in results()] == [high]

        def filtered(score):
            return nearest(
                c, query, user_id=uid, offering_id=offering, min_similarity=score
            )

        assert [h.resource_id for h in filtered(0)] == [high, low]
        assert filtered(0.7) == []
        (hit,) = results(1)
        assert hit.similarity == pytest.approx(0.6)
        assert (hit.title, hit.page_numbers, hit.source_refs) == ("Notes", [3], ["ref"])
        c.execute(
            "UPDATE public.course_memberships SET role='TA' WHERE user_id=%s", (uid,)
        )
        assert results(1)[0].resource_id == staff
        c.execute(
            """INSERT INTO public.resource_access(resource_id,offering_id,user_id)
                     VALUES (%s,%s,%s)""",
            (private, offering, uid),
        )
        assert results(1)[0].resource_id == private
        add("COURSE", 3, 4)
        assert len(nearest(c, query, user_id=uid, offering_id=offering)) == 3
        assert nearest(c, query, user_id=uid, offering_id=0, top_k=5) == []
        c.execute(
            "UPDATE public.users SET account_status='DISABLED' WHERE user_id=%s", (uid,)
        )
        assert results() == []
        c.execute(
            "UPDATE public.users SET account_status='ACTIVE' WHERE user_id=%s", (uid,)
        )
        c.execute("DELETE FROM public.course_memberships WHERE user_id=%s", (uid,))
        assert results() == []


def test_rerank_search(monkeypatch):
    from unittest.mock import MagicMock

    from acadence_rag.retrieval import service
    from acadence_rag.retrieval.models import SearchHit

    hits = [
        SearchHit(str(i), 1, 2, None, "text", str(i), ["H"], [i], [], 0.9 - i / 10)
        for i in range(4)
    ]
    nearest_mock = MagicMock(return_value=hits)
    model = MagicMock()
    model.return_value.predict.return_value = [-1, 2, 2, 3]
    monkeypatch.setattr(service, "_reranker", model)
    monkeypatch.setattr(service, "nearest", nearest_mock)
    monkeypatch.setattr(db, "connect", MagicMock())
    args = {"user_id": 1, "offering_id": 2, "encoder": MagicMock()}
    with pytest.raises(ValueError, match="Candidate"):
        search("q", candidate_k=2, **args)
    results = search("q", **args)
    assert nearest_mock.call_args.kwargs["top_k"] == 10
    assert nearest_mock.call_args.kwargs["min_similarity"] == -1.0
    assert [h.cosine_rank for h in results] == [4, 2, 3]
    assert [h.rerank_score for h in results] == [3, 2, 2]
    assert results[0].page_numbers == [3]
    assert results[0].similarity == hits[3].similarity
    model.return_value.predict.assert_called_once_with(
        [("q", f"H\n{i}") for i in range(4)], show_progress_bar=False
    )
    model.reset_mock()
    nearest_mock.return_value = hits[:3]
    assert search("q", rerank=False, **args) == hits[:3]
    assert nearest_mock.call_args.kwargs["min_similarity"] == 0.30
    assert nearest_mock.call_args.kwargs["top_k"] == 3
    nearest_mock.return_value = []
    assert search("q", candidate_k=15, **args) == []
    assert nearest_mock.call_args.kwargs["top_k"] == 15
    model.assert_not_called()


def test_low_cosine_needs_positive_pair_score(monkeypatch):
    from unittest.mock import MagicMock

    from acadence_rag.retrieval import service
    from acadence_rag.retrieval.models import SearchHit

    hits = [
        SearchHit(str(i), 1, 2, None, "text", str(i), [], [1], [], s)
        for i, s in enumerate([0.31, 0.20, 0.19])
    ]
    nearest_mock = MagicMock(return_value=hits)
    model = MagicMock()
    monkeypatch.setattr(service, "nearest", nearest_mock)
    monkeypatch.setattr(service, "_reranker", model)
    monkeypatch.setattr(db, "connect", MagicMock())
    args = {"user_id": 1, "offering_id": 2, "encoder": MagicMock()}
    model.return_value.predict.return_value = [-3, -1, 2]
    assert [h.chunk_id for h in search("objective?", **args)] == ["2", "0"]
    nearest_mock.return_value = hits[1:]
    model.return_value.predict.return_value = [-11, -10]
    assert search("unrelated?", **args) == []
    nearest_mock.return_value = []
    assert search("objective?", min_similarity=0.4, **args) == []
    assert nearest_mock.call_args.kwargs["min_similarity"] == 0.4
