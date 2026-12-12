"""Tests for app.document_classifier covering all 5 trade document types and uncertainty."""

from __future__ import annotations

import pytest

from app.document_classifier import DocumentClassifier
from app.schemas import ClassificationMethod, DocumentType


@pytest.mark.parametrize(
    ("filename", "text", "expected_type"),
    [
        (
            "doc1.txt",
            "COMMERCIAL INVOICE\nInvoice Number: INV-2026-01\nTotal Value: 25000\nCurrency: USD",
            DocumentType.COMMERCIAL_INVOICE,
        ),
        (
            "doc2.txt",
            "PACKING LIST\nPacking List Number: PL-88\nPackage Count: 100\nTotal Volume CBM: 7.2",
            DocumentType.PACKING_LIST,
        ),
        (
            "doc3.txt",
            "SHIPPING INSTRUCTIONS\nNotify Party: ABC Imports\nPort of Loading: INMAA\nPort of Discharge: SGSIN",
            DocumentType.SHIPPING_INSTRUCTIONS,
        ),
        (
            "doc4.txt",
            "OCEAN BILL OF LADING\nB/L No: BL-9921\nShipped on Board\nPort of Loading: Chennai",
            DocumentType.BILL_OF_LADING,
        ),
        (
            "doc5.txt",
            "CERTIFICATE OF ORIGIN\nCertificate Number: COO-551\nIssuing Authority: Chennai Chamber of Commerce\nCountry of Origin: India",
            DocumentType.CERTIFICATE_OF_ORIGIN,
        ),
    ],
)
def test_classifies_all_five_trade_document_types(
    filename: str, text: str, expected_type: DocumentType
) -> None:
    classifier = DocumentClassifier(llm_enabled=False)
    result = classifier.classify(filename=filename, extracted_text=text)

    assert result.document_type == expected_type
    assert result.confidence >= 0.45
    assert result.classification_method in {ClassificationMethod.KEYWORD_RULES, ClassificationMethod.HYBRID}


def test_uncertain_or_unknown_document_returns_other_for_review() -> None:
    classifier = DocumentClassifier(llm_enabled=False)
    result = classifier.classify(
        filename="scan_001.txt",
        extracted_text="Internal warehouse memo regarding forklift maintenance schedule.",
    )

    assert result.document_type == DocumentType.OTHER
    assert result.classification_method == ClassificationMethod.UNCERTAIN
    assert result.review_required is True
    assert result.confidence < 0.45


def test_llm_cannot_override_conflicting_source_evidence() -> None:
    """Stage 7.1 quality audit: LLM output cannot override deterministic or tied evidence."""
    from app.document_classifier import _LLMClassificationOutput

    classifier = DocumentClassifier(llm_enabled=True)
    classifier._classify_with_llm = lambda _fn, _txt: _LLMClassificationOutput(  # type: ignore[method-assign]
        document_type=DocumentType.BILL_OF_LADING,
        confidence=0.95,
    )

    # Contains Invoice signal (weak deterministic) and ZERO Bill of Lading keywords -> must not become B/L
    result = classifier.classify(
        filename="scan.txt",
        extracted_text="Invoice Number: INV-991\nMiscellaneous draft note.",
    )
    assert result.document_type == DocumentType.OTHER
    assert result.classification_method == ClassificationMethod.UNCERTAIN
    assert result.review_required is True
