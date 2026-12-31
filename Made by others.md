# Made by others

The license in `LICENSE` is for DungeonClips's own files. These parts come from other people and keep their own licenses.

| Part | Where | License |
| --- | --- | --- |
| Python 3.12 | `engine/` | PSF, in `engine/LICENSE.txt` |
| faster-whisper, CTranslate2, onnxruntime, tokenizers, numpy, PyAV, yt-dlp, huggingface_hub and the packages they need | `engine/Lib/site-packages/` | Mostly MIT, BSD and Apache 2.0. mutagen is GPL 2 or later, certifi and tqdm are MPL 2.0. Each one has its license in its own `.dist-info` folder |
| FFmpeg (a separate program that DungeonClips starts) | `tools/ffmpeg/` | GPL 3, in `tools/ffmpeg/LICENSE.txt`. Source: https://github.com/FFmpeg/FFmpeg and https://github.com/yt-dlp/FFmpeg-Builds. `ffmpeg -version` shows the exact version |
| WeSpeaker `voxceleb_resnet34_LM`, which tells voices apart | `models/voice.onnx` | CC BY 4.0, by the WeSpeaker project: https://github.com/wenet-e2e/wespeaker. The file comes from https://github.com/k2-fsa/sherpa-onnx |
| Whisper speech models `small.en` and `large-v3-turbo` | Downloaded with the first VOD, not in this folder | MIT, by OpenAI. Made ready for faster-whisper by Systran and mobiuslabs |
| Upscayl, `upscayl-bin.exe` (a separate program that DungeonClips starts) and its models `digital-art-4x` and `upscayl-standard-4x` | Downloaded with the button in Sharper pictures, not in this folder | The program is AGPL 3: https://github.com/upscayl/upscayl-ncnn, made from Real-ESRGAN-ncnn-vulkan by Xintao Wang. The models come from https://github.com/upscayl/upscayl, and its page doesn't say which license they have |
| Qwen3-TTS, the AI voices | Downloaded with the button in Voices, not in this folder | Apache 2.0, the code and the models, by the Qwen team: https://github.com/QwenLM/Qwen3-TTS and https://huggingface.co/Qwen |
| PyTorch and torchaudio, which run the AI voices | Same download | BSD: https://github.com/pytorch/pytorch. The version for NVIDIA cards also has the CUDA files of NVIDIA in it, under NVIDIA's own license |
| transformers, tokenizers, accelerate, safetensors, huggingface_hub, librosa, numba, llvmlite, numpy, scipy, scikit-learn, onnxruntime, soundfile, soxr and the packages they need, 47 in all | Same download. `parts/voicefiles.py` has every one with its version | Mostly MIT, BSD and Apache 2.0. soxr is LGPL 2.1 or later, certifi and tqdm are MPL 2.0. Each one has its license in its own `.dist-info` folder |
| The numbers of the fields in TikTok's chat messages, looked up in version 0.2.3 of tiktok-live-proto | `parts/tiktok.py`. Only the numbers, none of its code | Version 0.2.3 is MIT: https://www.npmjs.com/package/tiktok-live-proto/v/0.2.3. From 0.2.4 on it's AGPL 3, so don't copy from a newer one |
| three.js and the face model of MediaPipe, in BloxTuber | `apps/bloxtuber/app` | three.js is MIT, in `THREE-LICENSE.txt`. MediaPipe is Apache 2.0, by Google |
| Stream Remote, by The DM: https://www.twitch.tv/the_dungeon_master_ | Not in here. The phone remote is his idea, and it talks to a phone the same way as his app, so his Android app works with it. None of his code is in here. The music player with a credit for every song, the weather, the avatar of pictures, and chat and alerts on the phone are his ideas too, from Stream Remote 1.1 | His own |
