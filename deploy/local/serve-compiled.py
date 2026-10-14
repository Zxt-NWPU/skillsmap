"""Local review entry: migrations are explicit, no automatic model request."""
import argparse
from pathlib import Path
import sys

root=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(root/'apps/api/src'),str(root/'algorithms/src')]

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8000);args=parser.parse_args()
    from skillsmap.main import app
    from skillsmap.api.web_delivery import install_frontend
    import uvicorn
    install_frontend(app,root/'apps/web/dist')
    uvicorn.run(app,host='127.0.0.1',port=args.port,log_level='warning')
