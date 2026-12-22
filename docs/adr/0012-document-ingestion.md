# 0012: Document conversion with docling

## Context

The app needs the text, pictures and equations of each page, and their positions for the highlights.

## Decision

- docling reads the documents. The app accepts PDF, PNG, JPEG and WebP files, because docling gives no pages for Markdown and HTML files. The first bytes of the file select the type.
- docling runs in a separate process. Thus, the API does not load PyTorch, the memory is free after the conversion, and the conversion can be stopped. Only one conversion runs at a time.
- Each page becomes one source part, with an image, a text, text boxes and an embedding.
- Our code builds the page text from `iterate_items(page_no=...)`, and records the text range and the box of each block. The page export of docling keeps no positions, and it omits text that continues from the page before.
- Boxes have a top-left origin and are relative to the page size, from 0 to 1.
- PyTorch is the CPU version, from its own package index. RapidOCR runs with ONNX Runtime, because its PyTorch models have an old format that PyTorch refuses to load.
- OCR reads scanned pages, and pages with fonts that have no Unicode table. A character that stays unknown becomes U+FFFD.
- Formula enrichment is off, because it needs approximately 30 seconds for each formula on a CPU. Instead, one LLM call for each page with display formulas writes them as LaTeX from the page image. Only the text of the formula blocks changes, before the first save. If the answer stays invalid, the page keeps the raw text.
- The LLM does not transcribe complete pages. In a test, it was approximately 20 times slower than docling, its text positions were not accurate, and it left out rows of a complex table.

## Consequences

- docling gives boxes for text blocks. A highlight of single words needs the parsed page cells, and OCR gives only lines. The text box format permits these smaller boxes.
- The standard package needs PyTorch. The environment uses about 1.8 GB, and the models use about 1.1 GB. docling downloads the models at the first conversion.
- The CPU version is slower than a GPU, but it works on all computers and in CI.
- Formulas in a line of text, and complex tables, can have errors. The page image is the reference.
- The conversion needs the LLM service if the document has formulas.
- docling has the MIT license. Its default models have the licenses Apache-2.0 and CDLA-Permissive-2.0.
