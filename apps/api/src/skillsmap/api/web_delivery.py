"""Optional same-origin compiled UI; API routing/authorization remain unchanged."""
from pathlib import Path
from fastapi import HTTPException
from fastapi.responses import FileResponse


def install_frontend(app, directory):
    root=Path(directory).resolve()
    if not (root/'index.html').is_file():raise RuntimeError('Build the web app before starting the review server')

    @app.get('/{web_path:path}',include_in_schema=False)
    async def frontend(web_path:str):
        if web_path=='api' or web_path.startswith('api/'):
            raise HTTPException(404,'Not found')
        target=(root/web_path).resolve()
        if not target.is_relative_to(root):raise HTTPException(404,'Not found')
        if target.is_file():return FileResponse(target)
        if web_path.startswith('assets/') or Path(web_path).suffix:
            raise HTTPException(404,'Not found')
        return FileResponse(root/'index.html',headers={'Cache-Control':'no-cache'})
