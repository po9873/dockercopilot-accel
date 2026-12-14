#!/usr/bin/env python3
"""对上游 l429609201/dockerCopilot 的 internal/module/checkupdate.go 打补丁。

【2026-12-14 重构适配】上游把 checkSingleImage 里的 digest 获取改成了
singleflight（`d, errDigest := GetDigest(...)` + `remoteDigest, _ = v.(string)`），
旧的「在调用点插入重试」锚点已失效。改为在 GetDigest 自身做重试：
把原函数改名为 getDigestOnce，新增同名 GetDigest 包一层重试，
对所有调用点（含 singleflight 内的）一致生效。

上游该文件的行间普遍带空行（代码风格），因此多行锚点一律用正则容忍任意空行，
避免因空白差异误判「已重构」。

锚点不唯一或未命中时以非零码退出，让构建失败并通知维护者。
"""

import re
import sys
from pathlib import Path

TARGET = Path("upstream/internal/module/checkupdate.go")

FUNC_ANCHOR = "func GetDigest(url string, token string) (string, error) {"

FUNC_REPLACEMENT = '''// GetDigest 带同站重试：加速站随机分发到多个上游节点，个别节点故障时
// 表现为 525/403/空 digest，重试同一 URL 通常能命中健康节点。
// 最多额外重试 3 次，退避递增，全部失败才放弃。
func GetDigest(url string, token string) (string, error) {
\tvar digest string
\tvar err error
\tfor retry := 0; retry < 3; retry++ {
\t\tdigest, err = getDigestOnce(url, token)
\t\tif err == nil && digest != "" {
\t\t\treturn digest, nil
\t\t}
\t\ttime.Sleep(time.Duration(300*(retry+1)) * time.Millisecond)
\t}
\treturn digest, err
}

func getDigestOnce(url string, token string) (string, error) {'''

URL_PAT = re.compile(
    r'\turl := url2\.URL\{\n+\t\tScheme: "https",\n+\t\tHost:   host,\n+'
    r'\t\tPath:   fmt\.Sprintf\("/v2/%s/manifests/%s", img, tag\),\n+\t\}'
)

URL_REPLACEMENT = '''\tscheme := "https"
\taddr := host
\tif s, ok := strings.CutPrefix(host, "http://"); ok {
\t\tscheme, addr = "http", s
\t} else if s, ok := strings.CutPrefix(host, "https://"); ok {
\t\t// hubURL 归一后带 https:// 前缀，必须剥掉，否则 // 会被转义为 %2F
\t\tscheme, addr = "https", s
\t}
\turl := url2.URL{
\t\tScheme: scheme,
\t\tHost:   addr,
\t\tPath:   fmt.Sprintf("/v2/%s/manifests/%s", img, tag),
\t}'''


def ensure_time_import(text: str) -> str:
    head = text.split("func ")[0]
    if '"time"' in head:
        return text
    m = re.search(r'import \(\n+(\t"[^\n]+"\n+)', text)
    if not m:
        print("[patch_checkupdate] 找不到 import 块，无法加 time", file=sys.stderr)
        sys.exit(1)
    return text[:m.start(1)] + '\t"time"\n' + text[m.start(1):]


def main() -> int:
    if not TARGET.exists():
        print(f"[patch_checkupdate] 未找到 {TARGET}，请确认 upstream 检出路径", file=sys.stderr)
        return 1

    text = TARGET.read_text(encoding="utf-8")

    n = text.count(FUNC_ANCHOR)
    if n != 1:
        print(f"[patch_checkupdate] 锚点 getdigest-retry-wrapper 匹配 {n} 次（期望 1），"
              "上游 checkupdate.go 可能已重构", file=sys.stderr)
        return 1
    text = text.replace(FUNC_ANCHOR, FUNC_REPLACEMENT)

    n = len(URL_PAT.findall(text))
    if n != 1:
        print(f"[patch_checkupdate] 锚点 manifest-url-scheme 匹配 {n} 次（期望 1），"
              "上游 checkupdate.go 可能已重构", file=sys.stderr)
        return 1
    text = URL_PAT.sub(lambda m: URL_REPLACEMENT, text, count=1)

    text = ensure_time_import(text)
    TARGET.write_text(text, encoding="utf-8")
    print("[patch_checkupdate] checkupdate.go 同站重试（函数级）+ scheme 补丁已应用")
    return 0


if __name__ == "__main__":
    sys.exit(main())
