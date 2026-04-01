import re
import os
from typing import List, Dict
from pptx import Presentation
from transformers import pipeline
from pptx.enum.shapes import MSO_SHAPE_TYPE 
import fitz


class PPTHeaderChunker:
    """
    Header-based chunker for PowerPoint presentations.
    Uses slide titles as headers to create semantic chunks.
    """

    classifier = pipeline("zero-shot-classification", model="facebook/bart-large-mnli")
    SLIDE_TYPES = [
    # --- Intro & Company ---
    "cover",                        # Title slide with company name
    "about us",                     # Agency overview, mission, vision, values
    "why choose us",                # Unique selling points, differentiators

    # --- Client Understanding ---
    "problem statement",            # Client's current challenges and pain points
    "current situation analysis",   # Audit of client's existing marketing efforts
    "goals and objectives",         # What the client wants to achieve (KPIs, OKRs)
    "target audience",              # Buyer personas, demographics, psychographics
    "competitor analysis",          # Competitive landscape, SWOT, benchmarks

    # --- Services & Solutions ---
    "services overview",            # Full list of agency services offered
    "seo",                          # Search engine optimization specific slide
    "paid advertising",             # Google Ads, Meta Ads, PPC campaigns
    "social media marketing",       # Organic social media strategy and management
    "content marketing",            # Blog, video, content creation strategy
    "email marketing",              # Email campaigns, automation, nurture flows
    "web design and development",   # Website redesign, landing pages, UX
    "branding",                     # Brand identity, logo, messaging, positioning
    "influencer marketing",         # Creator partnerships, influencer campaigns
    "marketing automation",         # CRM, workflows, lead nurturing tools

    # --- Strategy & Execution ---
    "strategy and approach",        # Overall marketing plan and recommendations
    "campaign plan",                # Specific campaign details and creative concepts
    "channel strategy",             # Which channels to use and why
    "content calendar",             # Editorial calendar, posting schedule

    # --- Proof & Credibility ---
    "case study",                   # Client success stories with before/after
    "results and metrics",          # ROI, ROAS, CTR, conversions, performance data
    "testimonials",                 # Client reviews, quotes, social proof
    "portfolio",                    # Visual showcase of past work and creatives

    # --- Operations ---
    "team",                         # Team members, roles, expertise
    "tools and technology",         # Tech stack: Google Analytics, SEMrush, etc.
    "process and workflow",         # How the agency works step by step
    "timeline and milestones",      # Project phases, Gantt chart, delivery dates
    "reporting and communication",  # How and when you report to the client

    # --- Commercial ---
    "pricing and packages",         # Retainer, packages, cost breakdown
    "budget allocation",            # How the marketing budget will be spent
    "deliverables",                 # Exact list of what the client will receive
    "terms and conditions",         # Contract terms, payment terms, SLAs

    # --- Closing ---
    "call to action",               # Next steps, book a call, sign up
    "thank you",                    # Closing slide, contact information
    "appendix",                     # Backup data, additional references
]




    def __init__(self, max_chunk_size: int = 1000, chunk_overlap: int = 100):
        self.max_chunk_size = max_chunk_size
        self.chunk_overlap = chunk_overlap
    
    
    def _classify_slide_type(self, title: str, content: str) -> str:
        """Classify slide type using zero-shot classification."""
        text = f"{title}. {content[:300]}"
        result = self.classifier(text, candidate_labels=self.SLIDE_TYPES)
        top_label = result["labels"][0]
        top_score = result["scores"][0]
        if top_score < 0.3:
            return "other"
        return top_label.replace(" ", "_")


    def _split_by_sentences(self, text: str) -> List[str]:
        sentence_endings = re.compile(r'(?<=[.!?])\s+')
        return [s.strip() for s in sentence_endings.split(text) if s.strip()]
    
    def _get_sentence_overlap(self, text: str) -> str:
        sentences = self._split_by_sentences(text)
        overlap_sentences = []
        overlap_len= 0
        for s in reversed(sentences):
            if overlap_len + len(s) > self.chunk_overlap:
                break
            overlap_sentences.insert(0, s)
            overlap_len += len(s)
        return " ".join(overlap_sentences)
    
    def _extract_shapes_recursive(self, shapes, title_shape=None) -> list:
        content_parts = []
        for shape in shapes:
            if shape == title_shape:
               continue

            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                 nested_parts = self._extract_shapes_recursive(shape.shapes, title_shape)
                 content_parts.extend(nested_parts)
                 continue
            if shape.has_table:
                table = shape.table
                table_rows = []
                for row_idx, row in enumerate(table.rows):
                    cells=[
                        table.cell(row_idx, col_idx).text.strip()
                        for col_idx in range(len(table.columns))
                    ]
                    table_rows.append(" | ".join(cells))
                if table_rows:
                    header = table_rows[0]
                    separator = " | ".join(["---"] * len(table.columns))
                    table_text = "\n".join([header, separator] + table_rows[1:])
                    content_parts.append(f"[Table]:\n{table_text}")
                continue    

            if hasattr(shape, "text") and shape.text.strip():
                content_parts.append(shape.text.strip())
        return content_parts
                    
                    

    


        

    def _create_sub_chunks(self, text: str, metadata: Dict) -> List[Dict]:
        if len(text) <= self.max_chunk_size:
            return [{"content": text, "metadata": metadata}]

        chunks = []
        sentences = self._split_by_sentences(text)
        current_chunk = ""

        for sentence in sentences:
            if len(current_chunk) + len(sentence) + 1 <= self.max_chunk_size:
                current_chunk += (" " + sentence if current_chunk else sentence)
            else:
                if current_chunk:
                    chunks.append({"content": current_chunk.strip(), "metadata": metadata.copy()})
                overlap_text = self._get_sentence_overlap(current_chunk)
                current_chunk = overlap_text + " " + sentence

        if current_chunk.strip():
            chunks.append({"content": current_chunk.strip(), "metadata": metadata.copy()})
        return chunks

    def extract_from_pptx(self, filepath: str) -> List[Dict]:
        """Extract slides with titles and content from PPTX file."""
        prs = Presentation(filepath) 
        slides_data = []

        for slide_num, slide in enumerate(prs.slides, 1):
            # Get slide title
            title = ""
            if slide.shapes.title:
                title = slide.shapes.title.text.strip()

            content_parts = self._extract_shapes_recursive(
                slide.shapes, title_shape=slide.shapes.title
            )


                
           
                    
            speaker_notes = ""
            try:
                if slide.has_notes_slide:
                    notes_frame = slide.notes_slide.notes_text_frame
                    if notes_frame and notes_frame.text.strip():
                        speaker_notes = notes_frame.text.strip()
            except Exception:
                speaker_notes = ""

            slides_data.append({
                "slide_number": slide_num,
                "title": title if title else f"Slide {slide_num}",
                "content": "\n".join(content_parts),
                "speaker_notes": speaker_notes
            })

        return slides_data

    def chunk_from_file(self, filepath: str) -> List[Dict]:
        """Main method - chunk directly from a PPTX file."""
        
        presentation_name = os.path.splitext(os.path.basename(filepath))[0]
        slides_data = self.extract_from_pptx(filepath)

        chunks = []
        for slide in slides_data:
            has_content = bool(slide["content"].strip())
            has_notes = bool(slide["speaker_notes"].strip())

            if not has_content and not has_notes:
               
                if slide["title"] and slide["title"] != f"Slide {slide['slide_number']}":
                    slide["content"] = f"[Title-only slide]: {slide['title']}"
                else:
                    continue


            slide_type = self._classify_slide_type(slide["title"], slide["content"])
            

           

            metadata = {
                "source": presentation_name,
                "slide_number": slide["slide_number"],
                "header_title": slide["title"],
                "slide_type": slide_type,                          
                "has_speaker_notes": bool(slide["speaker_notes"]),
                "header_path": f"{presentation_name} > Slide {slide['slide_number']}: {slide['title']} [{slide_type}]"  # ← UPDATE
            }
            context_prefix = (
                f"[Deck: {presentation_name} | "
                f"Slide {slide['slide_number']}: {slide['title']} | "
                f"Section: {slide_type}]\n\n"
            )
            full_content = slide["content"]
            if slide["speaker_notes"]:
                full_content += f"\n\n[Speaker Notes]: {slide['speaker_notes']}"
            contextualized_content = context_prefix +full_content
            chunks.extend(self._create_sub_chunks(contextualized_content, metadata))

        return chunks


class PDFChunker:
    """
    Chapter-aware chunker for PDF textbooks.
    Reuses sentence splitting logic from PPTHeaderChunker.
    """

    BOOK_SECTION_TYPES = [
        "marketing fundamentals", "branding strategy", "digital marketing",
        "social media marketing", "content marketing", "SEO",
        "paid advertising", "email marketing", "consumer behavior",
        "market research", "pricing strategy", "competitive analysis",
        "marketing analytics", "influencer marketing", "public relations",
        "campaign planning", "customer segmentation", "positioning",
        "marketing mix", "case study", "other"
    ]

    def __init__(self, max_chunk_size: int = 1500, chunk_overlap: int = 200):
        self.max_chunk_size = max_chunk_size
        self.chunk_overlap = chunk_overlap
        # Reuse the same helper methods
        self._ppt_chunker = PPTHeaderChunker(max_chunk_size, chunk_overlap)

    def extract_from_pdf(self, filepath: str) -> List[Dict]:
        """Extract text page by page from a PDF."""
        doc = fitz.open(filepath)
        pages = []
        for i, page in enumerate(doc):
            text = page.get_text().strip()
            if text:
                pages.append({"page_number": i + 1, "text": text})
        doc.close()
        return pages

    def _detect_heading(self, text: str) -> str:
        """Extract the first line as a heading if it looks like one."""
        lines = text.strip().split("\n")
        if lines:
            first_line = lines[0].strip()
            # Short lines that are likely headings
            if len(first_line) < 100 and not first_line.endswith("."):
                return first_line
        return ""

    def chunk_from_file(self, filepath: str) -> List[Dict]:
        """Main method - chunk directly from a PDF file."""
        book_name = os.path.splitext(os.path.basename(filepath))[0]
        pages = self.extract_from_pdf(filepath)
        chunks = []

        for page_data in pages:
            text = page_data["text"]
            page_num = page_data["page_number"]
            heading = self._detect_heading(text)

            metadata = {
                "source": book_name,
                "page_number": page_num,
                "slide_number": page_num,       # compatibility with existing retriever
                "header_title": heading if heading else f"Page {page_num}",
                "has_speaker_notes": False,
                "type": "textbook",
                "header_path": f"{book_name} > Page {page_num}: {heading}" if heading else f"{book_name} > Page {page_num}"
            }

            # Add context prefix like your PPTX chunker does
            context_prefix = (
                f"[Book: {book_name} | "
                f"Page {page_num}"
                f"{': ' + heading if heading else ''}]\n\n"
            )

            contextualized_content = context_prefix + text

            # Reuse the same sub-chunking logic
            sub_chunks = self._ppt_chunker._create_sub_chunks(
                contextualized_content, metadata
            )
            chunks.extend(sub_chunks)

        return chunks