"""Run once online, before starting the offline server."""
from pathlib import Path
from huggingface_hub import snapshot_download
root=Path(__file__).resolve().parents[1]
snapshot_download(repo_id='microsoft/trocr-base-handwritten',local_dir=root/'models'/'trocr-base-handwritten',allow_patterns=['*.json','*.txt','*.model','*.safetensors','pytorch_model.bin'])
print('Handwriting model downloaded. Start run.py offline.')
