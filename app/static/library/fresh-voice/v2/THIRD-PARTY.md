# Fresh Voice 2.0.0 – third-party components

- Jirka (Czech), Piper Voices release v1.0.0: https://huggingface.co/rhasspy/piper-voices/tree/v1.0.0/cs/cs_CZ/jirka/medium . Repository declared MIT; exact model card is included (dataset CC0). Model SHA-256 and exact bytes in assets.json. Underlying training from lessac voice as declared by upstream.
- ONNX Runtime Web 1.18.0, Microsoft (MIT): https://github.com/microsoft/onnxruntime/tree/v1.18.0 ; ONNX-LICENSE.txt.
- @diffusionstudio/piper-wasm 1.0.0, package declares MIT, published source/build recipe: https://github.com/diffusion-studio/piper-wasm/tree/69522c832bd52d7c16389e9a8aee568065027689 ; PIPER-WASM-BUILD.md. Uses piper-phonemize (https://github.com/wide-video/piper-phonemize) and eSpeak NG (GPLv3: https://github.com/rhasspy/espeak-ng ; ESPEAK-COPYING.txt). The upstream recipe does not pin every transitive build-source revision. Before general commercial/public rollout, confirm the full corresponding-source and attribution obligations for the exact WASM binary and model with the maintainer; this is a technical pilot, not a licensing clearance. Do not remove these notices.

Fresh Voice runtime worker and adapter source are distributed in the canonical Fresh Library. No provider API calls or credentials; only inference on local browser CPU.
