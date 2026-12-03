# Local token reservation assets

Official OpenAI o200k_base encoding from https://github.com/openai/tiktoken/blob/main/tiktoken_ext/openai_public.py, used with the MIT-licensed tiktoken implementation; its license is reproduced alongside these assets. Public rank data: https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken

Rank SHA256: 446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d

Configuration extracted from the locked tiktoken 0.14.0 official factory. Runtime reads only these local, hash-verified assets and never downloads a tokenizer. A missing/mismatched asset or unknown encoding keeps the original byte ceiling. Reservations retain 2x serialized-token headroom, 1024 protocol tokens and 10,000 tokens per bounded image. All limits and uncertain-exposure accounting remain in force.
