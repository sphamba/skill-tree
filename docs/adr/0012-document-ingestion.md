# 0012: Document conversion with docling

## Context

The app needs the text, pictures and equations of each page, and their positions for the highlights.

## Decision

- docling reads the documents. The app accepts PDF, PNG, JPEG and WebP files, because docling gives no pages for Markdown and HTML files. The first bytes of the file select the type.
- docling runs in separate processes. Thus, the API does not load PyTorch, the memory is free after the conversion, and the conversion can be stopped. Only one conversion runs at a time.
- Each process converts runs of 10 pages, and writes their images before the next run. There is a maximum of one process for each 4 logical processors, and for each 4 GB of memory. On a computer with 8 cores, more processes or threads were not faster.
- Each process writes the number of pages and its finished pages to its standard output. The API process keeps this progress in memory only, because it is valid only while the conversion runs. After a restart, the conversion starts again, or the app uses the complete conversion that it kept.
- A complete conversion stays in the folder of the source until its pages are in the database. If the formula calls or the embeddings fail, the next run uses it. The file `converted.json` marks it, so a conversion that stopped is not used.
- A paragraph that continues on a page of a different run becomes two blocks. The text of each page does not change.
- The layout model uses ONNX Runtime. In parallel processes, it was approximately 1.4 times faster than with PyTorch.
- Each page becomes one source part, with an image, a text, text boxes and an embedding.
- Our code builds the page text from `iterate_items(page_no=...)`, and records the text range and the box of each block. The page export of docling keeps no positions, and it omits text that continues from the page before.
- Boxes have a top-left origin and are relative to the page size, from 0 to 1.
- PyTorch is the CPU version, from its own package index. RapidOCR runs with ONNX Runtime, because its PyTorch models have an old format that PyTorch refuses to load.
- OCR runs only on pages with little text, with pictures on more than half of the page, or with fonts that have no Unicode table. On the other pages, OCR made the conversion 1.6 times slower and changed almost no text. A character that stays unknown becomes U+FFFD.
- Formula enrichment is off, because it needs approximately 30 seconds for each formula on a CPU. Instead, one LLM call for each page with display formulas writes them as LaTeX from the page image. Each formula has a key such as F1, which is different from the number of its equation. Only the text of the formula blocks changes, before the first save. If the answer stays invalid, the page keeps the raw text.
- The LLM does not transcribe complete pages. In a test, it was approximately 20 times slower than docling, its text positions were not accurate, and it left out rows of a complex table.
- The app also shows the pages of a document that has no saved pages, for example before or during the conversion. The API draws the page from the original PDF for each request with PDFium, and saves nothing. The size and the quality are the same as those of the saved images. An uploaded image is its own page.
- PDFium runs in a separate process for each request, because a file from a user can stop it, and it is not thread-safe. The process has a limit of 15 seconds and 2 GB of memory (no memory limit on macOS), and gets no secrets from the environment. A maximum of two run at the same time. The process stops if the browser closes the connection.
- A page that the conversion skipped is also drawn from the original.
- The API answers with the status 422 and a reason if the PDF is damaged or has a password.

## Consequences

- docling gives boxes for text blocks. A highlight of single words needs the parsed page cells, and OCR gives only lines. The text box format permits these smaller boxes.
- The standard package needs PyTorch. The environment uses about 1.8 GB, and the models use about 1.1 GB. docling downloads the models at the first conversion.
- The CPU version is slower than a GPU, but it works on all computers and in CI. With 8 cores, it needs approximately 0.5 seconds for each page of a digital document, and 9 GB of memory.
- Formulas in a line of text, and complex tables, can have errors. The page image is the reference.
- The conversion needs the LLM service if the document has formulas.
- docling has the MIT license. Its default models have the licenses Apache-2.0 and CDLA-Permissive-2.0.
