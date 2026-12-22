from oculyx.reason.transformers_reasoner import whole_sentences


def test_a_cut_off_sentence_is_left_out_if_a_whole_one_remains():
    assert whole_sentences(" He sat on a chair and fell. Next to him is a") == "He sat on a chair and fell."
    assert whole_sentences("He fell next to a") == "He fell next to a"
    assert whole_sentences("") == ""
