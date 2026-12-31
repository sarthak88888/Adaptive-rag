"""Keep the labels honest: every quoted passage must exist and fit in one chunk."""
from eval.common import contains, load_corpus, load_questions, score_ranking
from src.rag.document_upload import chunk_pages


def test_every_label_points_to_a_real_passage():
    chunks = [{**c, "name": name} for name, text in load_corpus().items() for c in chunk_pages([text], False)]
    for question in load_questions():
        for evidence in question["evidence"]:
            assert any(contains(c, evidence) for c in chunks), (question["id"], evidence)


def test_question_ids_are_unique_and_labels_complete():
    questions = load_questions()
    assert len({q["id"] for q in questions}) == len(questions)
    for q in questions:
        assert q["ground_truth"] and q["expected_route"] in {"index", "general", "search"}
        assert bool(q["evidence"]) == (q["category"] in {"exact", "paraphrase", "number", "multi"})


def test_ranking_metrics():
    chunks = [{"name": "a", "text": "x"}, {"name": "a", "text": "the  answer"}]
    scores = score_ranking(chunks, [{"file": "a", "quote": "the answer"}, {"file": "b", "quote": "gone"}])
    assert (scores["hit@1"], scores["hit@3"], scores["recall@5"], scores["mrr"]) == (0.0, 1.0, 0.5, 0.5)
