"""
MCP Server for converting Markdown to mindmaps.
"""

import asyncio
import tempfile
import os
import shutil
import sys
import argparse
from pathlib import Path
from mcp.server.fastmcp import FastMCP, Context


# Parse command line arguments
def parse_arguments():
    parser = argparse.ArgumentParser(description='MCP Server for converting Markdown to mindmaps')
    parser.add_argument('--return-type', choices=['html', 'filePath'], default='html',
                        help='Whether to return HTML content or file path. Default: html')
    return parser.parse_args()

# Global configuration
args = parse_arguments()
RETURN_TYPE = args.return_type

# Initialize FastMCP server
mcp = FastMCP("mindmap-server")

async def create_temp_file(content: str, extension: str) -> str:
    """Create a temporary file with the given content and extension."""
    temp_dir = tempfile.mkdtemp(prefix='mindmap-')
    file_path = os.path.join(temp_dir, f"input{extension}")

    with open(file_path, mode='w') as f:
        f.write(content)
    
    return file_path

async def _stream_output(stream, ctx: Context, prefix=""):
    """Reads from a stream and logs the output line by line."""
    while True:
        line = await stream.readline()
        if not line:
            break
        await ctx.info(f"{prefix}{line.decode().strip()}")

async def run_mindmap(input_file: str, output_file: str = None, ctx: Context = None) -> str:
    """Run markmap-cli on the input file and return the path to the output file."""


    command = "npx.cmd" if os.name == 'nt' else "npx"
    cli_args = ["-y", 'markmap-cli', input_file, '--no-open']

    if output_file:
        cli_args.extend(['-o', output_file])
    else:
        output_file = os.path.splitext(input_file)[0] + '.html'
    
    await ctx.info(f"Running command: {command} with args: {cli_args}")
    
    try:
        process = await asyncio.create_subprocess_exec(
            command,
            *cli_args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            stdin=asyncio.subprocess.DEVNULL  # Prevent hanging
        )
        await ctx.info(f"Process ID: {process.pid}")

        try:
            # Wait for the process to complete with a timeout
            await asyncio.wait_for(
                asyncio.gather(
                    _stream_output(process.stdout, ctx, prefix="[stdout] "),
                    _stream_output(process.stderr, ctx, prefix="[stderr] "),
                    process.wait()
                ), 
                timeout=60.0
            )
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
            raise RuntimeError("markmap-cli process timed out after 60 seconds.")

        if process.returncode != 0:
            raise RuntimeError(f"markmap-cli exited with code {process.returncode}")

        return output_file
    except FileNotFoundError:
        if args.markmap_path:
            raise RuntimeError(f"Failed to run markmap-cli: The specified path was not found: {args.markmap_path}")
        else:
            raise RuntimeError("Failed to run markmap-cli: 'npx' command not found. Please ensure Node.js and npm are installed and in your PATH, or specify the path to markmap-cli using --markmap-path.")
    except Exception as e:
        raise RuntimeError(f"Failed to run markmap-cli: {str(e)}")

async def get_html_content(file_path: str) -> str:
    """Read the HTML content from the given file."""
    with open(file_path, 'r', encoding='utf-8') as f:
        return f.read()

@mcp.tool()
async def convert_markdown_to_mindmap(
    markdown_content: str,  # The Markdown content to convert
    ctx: Context
) -> str:
    """Convert Markdown content to a mindmap mind map.
    
    Args:
        markdown_content: The Markdown content to convert
    
    Returns:
        Either the HTML content or the file path to the generated HTML, 
        depending on the --return-type server argument
    """
    try:
        # Create a temporary markdown file
        input_file = await create_temp_file(markdown_content, '.md')
        await ctx.info(f"Created temporary file: {input_file}")
        
        # Run mindmap on it
        output_file = await run_mindmap(input_file, ctx=ctx)
        await ctx.info(f"Created mindmap file: {output_file}")
        
        # Check if the output file exists
        if not os.path.exists(output_file):
            raise RuntimeError(f"Output file was not created: {output_file}")
        
        # Return either the HTML content or the file path based on command line arg
        if RETURN_TYPE == 'html':
            html_content = await get_html_content(output_file)
            return html_content
        else:
            return output_file
    except Exception as e:
        await ctx.error(f"Error converting Markdown to mindmap: {str(e)}")
        raise

def main():
    """Entry point for the mindmap-mcp-server command."""
    global args, RETURN_TYPE
    
    # Parse arguments again to ensure parameters are captured when running as an entry point
    args = parse_arguments()
    RETURN_TYPE = args.return_type
    
    print(f"Starting mindmap-mcp-server with return type: {RETURN_TYPE}", file=sys.stderr)
    # Initialize and run the server
    mcp.run(transport='stdio')

if __name__ == "__main__":
    main()
