# 0012: Document ingestion with docling

## Status

docling is installed and the tables for the results exist. The ingestion is not implemented yet.

## Context

The app needs the text, pictures and equations of each page, and their positions for the highlights.

## Decision

- docling reads the documents. The first version accepts only PDF files and images, because docling gives no pages for Markdown and HTML files.
- Each page becomes one source part, with an image, a text, text boxes and an embedding.
- Our code builds the page text from `iterate_items(page_no=...)`, and records the text range and the box of each block. The page export of docling keeps no positions, and it omits text that continues from the page before.
- Boxes have a top-left origin and are relative to the page size, from 0 to 1.
- PyTorch is the CPU version, from its own package index. RapidOCR runs with ONNX Runtime, because its PyTorch models have an old format that PyTorch refuses to load.
- Formula enrichment is on, so that equations are available as LaTeX.

## Consequences

- docling gives boxes for text blocks. A highlight of single words needs the parsed page cells, and OCR gives only lines. The text box format permits these smaller boxes.
- The standard package needs PyTorch. The environment uses about 1.8 GB, and the models use about 1.1 GB. docling downloads the models at the first conversion.
- The CPU version is slower than a GPU, but it works on all computers and in CI.
- docling has the MIT license. Its default models have the licenses Apache-2.0 and CDLA-Permissive-2.0.
