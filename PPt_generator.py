

import re
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.enum.text import PP_ALIGN
from pptx.dml.color import RGBColor
from generator import PitchDeckGenerator
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class IdeaToPPTConverter:
    """Converts marketing ideas into a PowerPoint presentation"""
    
    def __init__(self):
        self.prs = Presentation()
        self.prs.slide_width = Inches(10)
        self.prs.slide_height = Inches(7.5)
    
    def parse_ideas(self, idea_text: str) -> list:
        """
        Parse the generated ideas text into structured format.
        Expected format:
        ### 1. Campaign Name
        **Channel:** ...
        **Concept:** ...
        **Inspired by:** ...
        """
        ideas = []
        
        # Split by idea headers (### Number. Title)
        idea_blocks = re.split(r'###\s+\d+\.\s+', idea_text)
        
        for block in idea_blocks[1:]:  # Skip first empty split
            lines = block.strip().split('\n')
            if not lines:
                continue
            
            # Extract title (first line)
            title = lines[0].strip()
            
            # Extract fields
            channel = ""
            concept = ""
            inspired_by = ""
            
            for line in lines[1:]:
                if line.startswith("**Channel:**"):
                    channel = line.replace("**Channel:**", "").strip()
                elif line.startswith("**Concept:**"):
                    concept = line.replace("**Concept:**", "").strip()
                elif line.startswith("**Inspired by:**"):
                    inspired_by = line.replace("**Inspired by:**", "").strip()
                elif concept and not line.startswith("**"):
                    # Continuation of concept
                    concept += " " + line.strip()
            
            ideas.append({
                "title": title,
                "channel": channel,
                "concept": concept,
                "inspired_by": inspired_by
            })
        
        logger.info(f"Parsed {len(ideas)} ideas from generated text")
        return ideas
    
    def create_title_slide(self, client_brief: str):
        """Create the title slide"""
        slide = self.prs.slides.add_slide(self.prs.slide_layouts[6])  # Blank layout
        
        # Add title
        left = Inches(0.5)
        top = Inches(2.5)
        width = Inches(9)
        height = Inches(1.5)
        
        title_box = slide.shapes.add_textbox(left, top, width, height)
        text_frame = title_box.text_frame
        text_frame.text = "Marketing Campaign Ideas"
        
        # Format title
        p = text_frame.paragraphs[0]
        p.font.size = Pt(54)
        p.font.bold = True
        p.font.color.rgb = RGBColor(0, 51, 102)
        p.alignment = PP_ALIGN.CENTER
        
        # Add subtitle with brief (truncated)
        subtitle_top = Inches(4)
        subtitle_height = Inches(1)
        subtitle_box = slide.shapes.add_textbox(left, subtitle_top, width, subtitle_height)
        subtitle_frame = subtitle_box.text_frame
        
        brief_preview = client_brief[:150] + "..." if len(client_brief) > 150 else client_brief
        subtitle_frame.text = f"Client Brief: {brief_preview}"
        
        p = subtitle_frame.paragraphs[0]
        p.font.size = Pt(16)
        p.font.color.rgb = RGBColor(64, 64, 64)
        p.alignment = PP_ALIGN.CENTER
    
    def create_idea_slide(self, idea: dict, idea_number: int):
        """Create a slide for a single marketing idea"""
        slide = self.prs.slides.add_slide(self.prs.slide_layouts[6])  # Blank layout
        
        # Add idea number and title
        left = Inches(0.5)
        top = Inches(0.5)
        width = Inches(9)
        height = Inches(1)
        
        title_box = slide.shapes.add_textbox(left, top, width, height)
        text_frame = title_box.text_frame
        text_frame.text = f"Idea #{idea_number}: {idea['title']}"
        
        p = text_frame.paragraphs[0]
        p.font.size = Pt(32)
        p.font.bold = True
        p.font.color.rgb = RGBColor(0, 51, 102)
        
        # Add channel tag
        channel_top = Inches(1.6)
        channel_box = slide.shapes.add_textbox(left, channel_top, Inches(3), Inches(0.4))
        channel_frame = channel_box.text_frame
        channel_frame.text = f" Channel: {idea['channel']}"
        
        p = channel_frame.paragraphs[0]
        p.font.size = Pt(14)
        p.font.bold = True
        p.font.color.rgb = RGBColor(255, 102, 0)
        
        # Add concept (main content)
        concept_top = Inches(2.2)
        concept_height = Inches(3.5)
        concept_box = slide.shapes.add_textbox(left, concept_top, width, concept_height)
        concept_frame = concept_box.text_frame
        concept_frame.word_wrap = True
        
        # Add "Concept:" label
        p = concept_frame.paragraphs[0]
        p.text = "Concept:"
        p.font.size = Pt(16)
        p.font.bold = True
        p.font.color.rgb = RGBColor(0, 0, 0)
        p.space_after = Pt(8)
        
        # Add actual concept text
        p = concept_frame.add_paragraph()
        p.text = idea['concept']
        p.font.size = Pt(14)
        p.font.color.rgb = RGBColor(64, 64, 64)
        p.space_after = Pt(12)
        p.line_spacing = 1.3
        
        # Add inspired by
        inspired_top = Inches(6)
        inspired_box = slide.shapes.add_textbox(left, inspired_top, width, Inches(0.8))
        inspired_frame = inspired_box.text_frame
        inspired_frame.text = f"💡 Inspired by: {idea['inspired_by']}"
        
        p = inspired_frame.paragraphs[0]
        p.font.size = Pt(11)
        p.font.italic = True
        p.font.color.rgb = RGBColor(128, 128, 128)
    
    def save(self, filename: str):
        """Save the presentation"""
        self.prs.save(filename)
        logger.info(f"PowerPoint saved as: {filename}")


def generate_ideas_to_ppt(query: str, output_file: str = "marketing_ideas.pptx", top_k: int = 10):
    """
    Main function: Generate ideas and convert to PowerPoint
    
    Args:
        query: Client brief
        output_file: Name of the output PowerPoint file
        top_k: Number of context chunks for RAG
    """
    logger.info("Starting idea generation...")
    
    # Step 1: Generate ideas using your existing RAG pipeline
    generator = PitchDeckGenerator()
    result = generator.generate(query=query, top_k=top_k)
    
    if result["answer"] == "No relevant information found in the pitch decks for this query.":
        logger.error(" No relevant information found.")
        return None
    
    logger.info("Ideas generated successfully")
    
    # Step 2: Parse ideas
    converter = IdeaToPPTConverter()
    ideas = converter.parse_ideas(result["answer"])
    
    if not ideas:
        logger.error(" Failed to parse ideas from generated text")
        return None
    
    # Step 3: Create PowerPoint
    logger.info(f"Creating PowerPoint with {len(ideas)} slides...")
    
    # Add title slide
    converter.create_title_slide(query)
    
    # Add one slide per idea
    for idx, idea in enumerate(ideas, 1):
        converter.create_idea_slide(idea, idx)
    
    # Save
    converter.save(output_file)
    
    return {
        "file": output_file,
        "total_ideas": len(ideas),
        "sources": result["sources"],
        "usage": result["usage"]
    }


# --- CLI Usage ---
if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Generate marketing ideas and export to PowerPoint")
    parser.add_argument("query", type=str, help="Client brief")
    parser.add_argument("--output", type=str, default="marketing_ideas.pptx", help="Output file name")
    parser.add_argument("--top_k", type=int, default=10, help="Number of chunks for RAG")
    
    args = parser.parse_args()
    
    result = generate_ideas_to_ppt(
        query=args.query,
        output_file=args.output,
        top_k=args.top_k
    )
    
    if result:
        print(f"\n SUCCESS!")
        print(f"   PowerPoint file: {result['file']}")
        print(f"   Total ideas: {result['total_ideas']}")
        print(f"   Tokens used: {result['usage']['total_tokens']}")
