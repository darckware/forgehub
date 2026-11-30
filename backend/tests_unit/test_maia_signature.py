from app.mcp.maia_signature import SIGNATURE, sign_whatsapp


def test_whatsapp_has_one_exact_signature():
    expected = "Recebi o relato.\n\nMaia | Personal Assistant\nby Marcelo Darck"
    for suffix in ("", SIGNATURE, "— Maia | Personal Assistant",
                   "🤖 Maia, Assistente Virtual do Marcelo Darck", SIGNATURE + "\n" + SIGNATURE):
        assert sign_whatsapp(f"Recebi o relato.\n\n{suffix}") == expected


def test_empty_or_signature_only_message_is_not_created():
    assert sign_whatsapp(SIGNATURE) == ""
    assert sign_whatsapp("") == ""


def test_text_mentioning_maia_is_preserved():
    assert sign_whatsapp("A Maia acompanha esse caso.") == "A Maia acompanha esse caso.\n\n" + SIGNATURE
