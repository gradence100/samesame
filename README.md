# samesame — 按内容查找重复文件

扫描目录树，计算每个文件的 SHA256，按哈希分组，找出内容完全相同的文件（不只看文件名）。

就像翻出小时候的旧收音机零件箱，把一模一样的螺丝归到一起。

## 用法

```bash
# 扫描当前目录
python3 samesame.py

# 扫描指定目录
python3 samesame.py /path/to/scan

# JSON 输出（适合脚本消费）
python3 samesame.py . --json

# 只看大文件的重复（跳过 1MB 以下文件）
python3 samesame.py . --min-size 1MB

# 不跳过隐藏文件（默认跳过 . 开头的文件/目录）
python3 samesame.py . --no-skip-hidden

# 不读取 .gitignore（默认读取并跳过匹配的文件）
python3 samesame.py . --no-gitignore
```

## 输出示例

```
=== 2cf24dba5fb0...  (3 files, 5.0 B each, 10.0 B wasted) ===
  a.txt
  b.txt
  sub/c.txt

=== e3b0c44298fc...  (2 files, 1.2 KB each, 1.2 KB wasted) ===
  docs/template.md
  backup/template.md

Summary: 5 duplicate files in 2 groups
Wasted space: 1.2 KB
```

### JSON 格式

```json
{
  "duplicate_groups": [
    {
      "sha256": "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824",
      "size": 5,
      "count": 3,
      "wasted_bytes": 10,
      "files": ["a.txt", "b.txt", "sub/c.txt"]
    }
  ],
  "total_groups": 1,
  "total_duplicate_files": 3,
  "total_wasted_bytes": 10
}
```

## 功能

- **SHA256 内容哈希**：不依赖文件名，真正按内容比较
- **.gitignore 感知**：读取目标目录的 `.gitignore`，跳过匹配的文件（可关闭）
- **智能跳过**：默认跳过 `.git`、`__pycache__`、`node_modules`、`target` 等常见目录，以及 `.pyc`、`.o` 等二进制文件
- **文件大小过滤**：`--min-size 1MB` 跳过小文件，减少噪音
- **浪费空间统计**：每组和总计显示可回收的磁盘空间
- **JSON 输出**：`--json` 输出结构化数据，方便脚本处理
- **纯 Python 3 标准库**：零外部依赖

## 设计要点

- 64KB 分块读取哈希值，内存友好
- 对不可读文件静默跳过，不中断扫描
- 结果按浪费空间降序排列，最先看到最值得处理的问题

## 运行测试

```bash
python3 -m pytest test_samesame.py -v
```

## 许可证

MIT
