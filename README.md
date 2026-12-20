# nds2cia

Nintendo DS ゲームを 3DS 上でネイティブ(エミュレータを使わずに)動かす方法の調査と実験。

- [docs/RESEARCH.md](docs/RESEARCH.md): 静的コンパイル(ネイティブ移植)の調査報告
- `tools/ndsinfo.py`: ROM のヘッダ、ARM9/ARM7、オーバーレイ表を表示する(何も書き出さない)
- `tools/gcc_survey.sh`: dsd/mwcc 形式のデコンパイルを devkitARM GCC で構文チェックし、ファイルごとの最初のエラーを記録する
- `experiments/memprobe`: 3DS で DS のアドレスにメモリを配置できるかを調べる実機プローブ

このリポジトリにはゲームのコードやデータを含めません。ROM と、ROM から作ったものはすべて手元だけで扱います。
