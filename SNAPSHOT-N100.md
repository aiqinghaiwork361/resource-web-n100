# resource_web N100 :5000 快照
2026-12-19 从 N100 /vol2/1000/docker/resource_web 脱敏快照，供 GPT 优化评审。
排除：.env*、data/、logs/、*.bak*、.git、__pycache__、.hermes*、字体二进制 static/fonts/*.woff2（连接器仅支持 UTF-8）。
注意：N100 本地旧 git 曾跟踪 .env，本快照不含该历史，切勿把旧 .git 推上 GitHub。
对照：D1581 :5000 版已在 https://github.com/aiqinghaiwork163/resource_web (master)。
