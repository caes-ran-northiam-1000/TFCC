"""Enhanced markdown renderer with syntax highlighting, tables, and math support."""
from __future__ import annotations

import re
from typing import Optional

from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication


class MarkdownRenderer:
    """Render markdown with enhanced features: syntax highlighting, tables, math."""
    
    def __init__(self, theme: str = "dark"):
        self.theme = theme
        self._pygments_available = False
        self._markdown_it_available = False
        self._markdown_available = False
        self._katex_available = False
        
        # Try to import optional dependencies
        try:
            import pygments
            from pygments import highlight
            from pygments.lexers import get_lexer_by_name, guess_lexer
            from pygments.formatters import HtmlFormatter
            self.pygments = pygments
            self.highlight = highlight
            self.get_lexer_by_name = get_lexer_by_name
            self.guess_lexer = guess_lexer
            self.HtmlFormatter = HtmlFormatter
            self._pygments_available = True
        except ImportError:
            pass
        
        try:
            import markdown_it
            self.markdown_it = markdown_it
            self._markdown_it_available = True
        except ImportError:
            pass
        
        try:
            import markdown
            self.markdown = markdown
            self._markdown_available = True
        except ImportError:
            pass
    
    def render(self, text: str, include_images: bool = True) -> str:
        """Render markdown to HTML with all enhancements."""
        if not text:
            return ""
        
        # First, escape HTML to prevent XSS
        html = self._escape_html(text)
        
        # Process code blocks with syntax highlighting
        html = self._process_code_blocks(html)
        
        # Process inline code
        html = self._process_inline_code(html)
        
        # Use markdown-it-py if available for better rendering (tables, etc.)
        if self._markdown_it_available:
            html = self._render_with_markdown_it(html)
        elif self._markdown_available:
            html = self._render_with_markdown(html)
        else:
            # Fallback to basic markdown processing
            html = self._render_basic_markdown(html)
        
        # Process math (LaTeX)
        html = self._process_math(html)
        
        # Process images if enabled
        if include_images:
            html = self._process_images(html)
        
        return html
    
    def _escape_html(self, text: str) -> str:
        """Basic HTML escaping."""
        return (text.replace("&", "&amp;")
                   .replace("<", "&lt;")
                   .replace(">", "&gt;"))
    
    def _process_code_blocks(self, text: str) -> str:
        """Process ```code``` blocks with syntax highlighting."""
        if not self._pygments_available:
            # Still wrap in <pre><code> without highlighting
            return re.sub(
                r'```(\w*)\n(.*?)```',
                lambda m: f'<pre><code class="language-{m.group(1) or "text"}">{m.group(2)}</code></pre>',
                text,
                flags=re.DOTALL
            )
        
        def highlight_block(match):
            lang = match.group(1) or "text"
            code = match.group(2)
            try:
                lexer = self.get_lexer_by_name(lang)
            except Exception:
                try:
                    lexer = self.guess_lexer(code)
                except Exception:
                    lexer = self.get_lexer_by_name("text")
            
            formatter = self.HtmlFormatter(
                style="monokai" if self.theme == "dark" else "default",
                linenos=False,
                cssclass="highlight"
            )
            highlighted = self.highlight(code, lexer, formatter)
            # Add copy button
            copy_button = f'<button class="copy-button" onclick="copyCode(this)">Copy</button>'
            return highlighted.replace('<div class="highlight">', f'<div class="highlight">{copy_button}')
        
        return re.sub(r'```(\w*)\n(.*?)```', highlight_block, text, flags=re.DOTALL)
    
    def _process_inline_code(self, text: str) -> str:
        """Process inline `code` spans."""
        return re.sub(r'`([^`]+)`', r'<code class="inline-code">\1</code>', text)
    
    def _render_with_markdown_it(self, text: str) -> str:
        """Render using markdown-it-py for better table support."""
        md = self.markdown_it.MarkdownIt()
        md.enable(["table", "strikethrough"])
        return md.render(text)
    
    def _render_with_markdown(self, text: str) -> str:
        """Render using python-markdown with extensions."""
        extensions = ["tables", "fenced_code", "codehilite"]
        try:
            return self.markdown.markdown(text, extensions=extensions)
        except Exception:
            return self._render_basic_markdown(text)
    
    def _render_basic_markdown(self, text: str) -> str:
        """Basic markdown rendering without external libraries."""
        lines = text.split("\n")
        result = []
        in_code_block = False
        in_list = False
        
        for line in lines:
            # Headers
            if line.startswith("#"):
                level = len(line) - len(line.lstrip("#"))
                if level <= 6:
                    content = line.lstrip("#").strip()
                    result.append(f"<h{level}>{content}</h{level}>")
                    continue
            
            # Code blocks
            if line.strip().startswith("```"):
                in_code_block = not in_code_block
                continue
            
            if in_code_block:
                result.append(f"<code>{line}</code>")
                continue
            
            # Bold/italic
            line = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', line)
            line = re.sub(r'\*(.+?)\*', r'<em>\1</em>', line)
            line = re.sub(r'__(.+?)__', r'<strong>\1</strong>', line)
            line = re.sub(r'_(.+?)_', r'<em>\1</em>', line)
            
            # Links
            line = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<a href="\2">\1</a>', line)
            
            # Lists
            if line.strip().startswith(("- ", "* ", "+ ")):
                if not in_list:
                    result.append("<ul>")
                    in_list = True
                content = line.strip()[2:]
                result.append(f"<li>{content}</li>")
            elif in_list and not line.strip():
                result.append("</ul>")
                in_list = False
            else:
                if in_list:
                    result.append("</ul>")
                    in_list = False
                if line.strip():
                    result.append(f"<p>{line}</p>")
        
        if in_list:
            result.append("</ul>")
        
        return "\n".join(result)
    
    def _process_math(self, text: str) -> str:
        """Process LaTeX math expressions (both inline and block)."""
        # Block math: $$...$$
        text = re.sub(
            r'\$\$([^$]+)\$\$',
            r'<div class="math-block">\1</div>',
            text
        )
        
        # Inline math: $...$
        text = re.sub(
            r'\$([^$]+)\$',
            r'<span class="math-inline">\1</span>',
            text
        )
        
        return text
    
    def _process_images(self, text: str) -> str:
        """Process markdown image syntax and base64 images."""
        # Markdown images: ![alt](url)
        text = re.sub(
            r'!\[([^\]]*)\]\(([^)]+)\)',
            r'<img src="\2" alt="\1" style="max-width:100%;border-radius:8px;margin:8px 0;">',
            text
        )
        
        return text
    
    def get_css(self, palette: QPalette | None = None) -> str:
        """Get CSS for the rendered markdown."""
        palette = palette or QApplication.palette()
        colors = {
            "base": palette.color(QPalette.ColorRole.Base).name(),
            "alternate": palette.color(QPalette.ColorRole.AlternateBase).name(),
            "border": palette.color(QPalette.ColorRole.Mid).name(),
            "text": palette.color(QPalette.ColorRole.Text).name(),
            "muted": palette.color(QPalette.ColorRole.PlaceholderText).name(),
            "accent": palette.color(QPalette.ColorRole.Highlight).name(),
            "accent_text": palette.color(QPalette.ColorRole.HighlightedText).name(),
        }
        css = f"""
        <style>
        .highlight {{ background: {colors["alternate"]}; padding: 16px; border-radius: 8px; overflow-x: auto; position: relative; }}
        .highlight pre {{ margin: 0; }}
        .highlight code {{ font-family: 'Fira Code', 'Consolas', monospace; font-size: 14px; }}
        .inline-code {{ background: {colors["alternate"]}; padding: 2px 6px; border-radius: 4px; font-family: monospace; }}
        table {{ border-collapse: collapse; width: 100%; margin: 16px 0; }}
        th, td {{ border: 1px solid {colors["border"]}; padding: 8px 12px; text-align: left; }}
        th {{ background: {colors["alternate"]}; font-weight: 600; }}
        tr:nth-child(even) {{ background: {colors["base"]}; }}
        .math-block {{ background: {colors["alternate"]}; padding: 16px; border-radius: 8px; margin: 16px 0; text-align: center; }}
        .math-inline {{ font-style: italic; }}
        .copy-button {{
            position: absolute;
            top: 8px;
            right: 8px;
            background: {colors["base"]};
            border: 1px solid {colors["border"]};
            color: {colors["text"]};
            padding: 4px 8px;
            border-radius: 4px;
            cursor: pointer;
            font-size: 12px;
            opacity: 0;
            transition: opacity 0.2s;
        }}
        .copy-button:hover {{ background: {colors["alternate"]}; }}
        .highlight:hover .copy-button {{ opacity: 1; }}
        a {{ color: {colors["accent"]}; }}
        .copy-button:focus {{ outline: 1px solid {colors["accent"]}; }}
        </style>
        <script>
        function copyCode(button) {{
            var codeBlock = button.parentElement.querySelector('code');
            var text = codeBlock.innerText;
            navigator.clipboard.writeText(text).then(function() {{
                button.textContent = 'Copied!';
                setTimeout(function() {{
                    button.textContent = 'Copy';
                }}, 2000);
            }}).catch(function(err) {{
                button.textContent = 'Failed';
                setTimeout(function() {{
                    button.textContent = 'Copy';
                }}, 2000);
            }});
        }}
        </script>
        """
        
        if self._pygments_available:
            css += self.HtmlFormatter(
                style="monokai" if self.theme == "dark" else "default"
            ).get_style_defs()
        
        return css


def render_markdown(text: str, theme: str = "dark", include_images: bool = True) -> str:
    """Convenience function to render markdown."""
    renderer = MarkdownRenderer(theme)
    html = renderer.render(text, include_images)
    css = renderer.get_css()
    return f"{css}\n{html}"
