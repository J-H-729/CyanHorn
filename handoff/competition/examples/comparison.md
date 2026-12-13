# MIT xv6 RISC\-V 与 OSKernel2021\-404

- 历史候选 5 个
- 函数配对 8 组，8 组已对照固定源码，8 组职责配对待复核
- 源码引用已核验 16 / 16 处
- MIT xv6 RISC\-V 固定提交：`fa2ddcb7ca87a77af579380a6eafd5aff163b44f`
- OSKernel2021\-404 固定提交：`8ffb4015950058f318d91c327789c05fb51fe02f`


## 历史候选排名

检索词 **C RISC\-V memory kalloc scheduler filesystem**。已指定检索词，按 BM25 相关性排序。

| 排名 | 历史作品 | 固定提交 | 项目函数哈希重合 | BM25 得分 | 对照 |
| --- | --- | --- | --- | --- | --- |
| 1 | OSKernel2021\-404 | `8ffb4015950058f318d91c327789c05fb51fe02f` | 0 / 198 | 4.89 | 本次对照 |
| 2 | FTL OS | `f3f76b6b72001972834d429bd0f90cbc0e612a7e` | 0 / 198 | 2.80 |  |
| 3 | OSKernel2022\-X | `6c6b40220728fa968997217992a4a63ce56474c7` | 0 / 198 | 2.62 |  |
| 4 | ChCore | `ff0d5de7c5b01fe46340bf12f1592965f754a812` | 0 / 198 | 1.98 |  |
| 5 | NighthawkOS | `db76d0767aaf6697364aab7508b4593bce2b345b` | 0 / 198 | 1.21 |  |


## 函数与源码证据

源码核验确认函数定义的位置和内容。调用关系来自静态索引，函数职责需要复核，运行行为还需测试。

项目源码共有 0 个相同的函数哈希。计入依赖、测试和构建目录后共有 0 个。配对样例已排除辅助目录。相同哈希仅表示函数定义字节相同。


- virtio\_disk\_rw · 同模块同名 · 职责配对待复核
  - 两侧均调用了索引中可定位的函数 alloc3\_desc、free\_chain。
  - 待比作品 · mit\_xv6 · kernel/virtio\_disk\.c:215–298 · 源码已核验
    函数定义覆盖 84 行。
    - 第 220 行 · acquire\(&amp;disk\.vdisk\_lock\);
    - 第 229 行 · if \(alloc3\_desc\(idx\) == 0\) \{
    - 第 297 行 · release\(&amp;disk\.vdisk\_lock\);
  - 历史作品 · 2021\_oskernel404 · drivers/sdcard/virtio\_disk\.c:175–260 · 源码已核验
    函数定义覆盖 86 行。
    - 第 189 行 · if\(alloc3\_desc\(idx\) == 0\) \{
    - 第 193 行 · do\_block\(&amp;current\_running\-&gt;list, &amp;fileop\_queue\);
    - 第 257 行 · free\_chain\(idx\[0\]\);
- alloc3\_desc · 同模块同名 · 职责配对待复核
  - 两侧均调用了索引中可定位的函数 alloc\_desc、free\_desc。
  - 待比作品 · mit\_xv6 · kernel/virtio\_disk\.c:201–213 · 源码已核验
    函数定义覆盖 13 行。
    - 第 205 行 · idx\[i\] = alloc\_desc\(\);
    - 第 208 行 · free\_desc\(idx\[j\]\);
  - 历史作品 · 2021\_oskernel404 · drivers/sdcard/virtio\_disk\.c:161–173 · 源码已核验
    函数定义覆盖 13 行。
    - 第 165 行 · idx\[i\] = alloc\_desc\(\);
    - 第 168 行 · free\_desc\(idx\[j\]\);
- free\_chain · 同模块同名 · 职责配对待复核
  - 两侧均调用了索引中可定位的函数 free\_desc。
  - 待比作品 · mit\_xv6 · kernel/virtio\_disk\.c:185–197 · 源码已核验
    函数定义覆盖 13 行。第 188 行的循环条件是 1。
    - 第 191 行 · free\_desc\(i\);
  - 历史作品 · 2021\_oskernel404 · drivers/sdcard/virtio\_disk\.c:149–159 · 源码已核验
    函数定义覆盖 11 行。第 152 行的循环条件是 1。
    - 第 153 行 · free\_desc\(i\);
- virtio\_disk\_init · 同模块同名 · 职责配对待复核
  - 候选依据为同模块同名。两侧是否承担相同职责仍需核对。
  - 待比作品 · mit\_xv6 · kernel/virtio\_disk\.c:61–153 · 源码已核验
    函数定义覆盖 93 行。
    - 第 66 行 · initlock\(&amp;disk\.vdisk\_lock, "virtio\_disk"\);
    - 第 68 行 · if \(\*R\(VIRTIO\_MMIO\_MAGIC\_VALUE\) \!= 0x74726976 \|\|
    - 第 150 行 · \*R\(VIRTIO\_MMIO\_STATUS\) = status;
  - 历史作品 · 2021\_oskernel404 · drivers/sdcard/virtio\_disk\.c:53–117 · 源码已核验
    函数定义覆盖 65 行。
    - 第 60 行 · if\(\*R\(VIRTIO\_MMIO\_MAGIC\_VALUE\) \!= 0x74726976 \|\|
    - 第 61 行 · \*R\(VIRTIO\_MMIO\_VERSION\) \!= 1 \|\|
    - 第 104 行 · \*R\(VIRTIO\_MMIO\_QUEUE\_PFN\) = \(\(uint64\)disk\.pages\) &gt;&gt; PGSHIFT;
- virtio\_disk\_intr · 同模块同名 · 职责配对待复核
  - 候选依据为同模块同名。两侧是否承担相同职责仍需核对。
  - 待比作品 · mit\_xv6 · kernel/virtio\_disk\.c:300–333 · 源码已核验
    函数定义覆盖 34 行。
    - 第 303 行 · acquire\(&amp;disk\.vdisk\_lock\);
    - 第 311 行 · \*R\(VIRTIO\_MMIO\_INTERRUPT\_ACK\) = \*R\(VIRTIO\_MMIO\_INTERRUPT\_STATUS\) &amp; 0x3;
    - 第 332 行 · release\(&amp;disk\.vdisk\_lock\);
  - 历史作品 · 2021\_oskernel404 · drivers/sdcard/virtio\_disk\.c:262–283 · 源码已核验
    函数定义覆盖 22 行。
    - 第 272 行 · assert\(0\);
    - 第 275 行 · do\_unblock\(fileop\_queue\.next\);
    - 第 280 行 · \*R\(VIRTIO\_MMIO\_INTERRUPT\_ACK\) = \*R\(VIRTIO\_MMIO\_INTERRUPT\_STATUS\) &amp; 0x3;
- kfree · 同模块同名 · 职责配对待复核
  - 候选依据为同模块同名。两侧是否承担相同职责仍需核对。
  - 待比作品 · mit\_xv6 · kernel/kalloc\.c:46–63 · 源码已核验
    函数定义覆盖 18 行。
    - 第 52 行 · panic\("kfree"\);
    - 第 55 行 · memset\(pa, 1, PGSIZE\);
    - 第 62 行 · release\(&amp;kmem\.lock\);
  - 历史作品 · 2021\_oskernel404 · kernel/mm/mm\.c:444–447 · 源码已核验
    函数定义覆盖 4 行。
    - 第 446 行 · freePage\(p\);
- memcmp · 名称线索 · 参数与函数体对照 · 职责配对待复核
  - 两侧均有 3 个形参。函数体均包含循环及递增、递减或累加操作。
  - 待比作品 · mit\_xv6 · kernel/string\.c:14–28 · 源码已核验
    函数定义覆盖 15 行。
  - 历史作品 · 2021\_oskernel404 · libs/string\.c:19–27 · 源码已核验
    函数定义覆盖 9 行。
  - 固定样本实测 · 12 组中有 2 组输出不同
    输入按十六进制列出。char 有符号时，两组高位字节的返回值正负相反。改用无符号 char 后，本组输入的返回值一致。
    两侧函数定义的哈希与固定样本一致。下表来自独立编译的主机测试，未运行上传代码或完整内核。结果只适用于所列输入、类型和编译选项。
    gcc\.EXE \(Rev6, Built by MSYS2 project\) 16\.2\.0 · x86\_64\-w64\-mingw32 · \-std=c11 \-O0 \-fno\-builtin
    待比侧样本 fa2ddcb7ca87 · 历史侧样本 8ffb40159500

    | char 类型 | 输入条件 | 待比侧 | 历史侧 |
    | --- | --- | --- | --- |
    | 有符号 | 4142 与 4143，比较 0 字节 | 0 | 0 |
    | 有符号 | 4142 与 4142，比较 2 字节 | 0 | 0 |
    | 有符号 | 4142 与 4143，比较 2 字节 | \-1 | \-1 |
    | 有符号 | 4143 与 4142，比较 2 字节 | 1 | 1 |
    | 有符号 | 80 与 00，比较 1 字节 | 128 | \-128 **不同** |
    | 有符号 | 00 与 FF，比较 1 字节 | \-255 | 1 **不同** |
    | 无符号 | 4142 与 4143，比较 0 字节 | 0 | 0 |
    | 无符号 | 4142 与 4142，比较 2 字节 | 0 | 0 |
    | 无符号 | 4142 与 4143，比较 2 字节 | \-1 | \-1 |
    | 无符号 | 4143 与 4142，比较 2 字节 | 1 | 1 |
    | 无符号 | 80 与 00，比较 1 字节 | 128 | 128 |
    | 无符号 | 00 与 FF，比较 1 字节 | \-255 | \-255 |

- memmove · 名称线索 · 参数与函数体对照 · 职责配对待复核
  - 待比作品中，同时出现递增和递减指针的复制语句。历史作品中，第一个循环正常退出时 len 已为 0，紧接着的第二个循环仍要求 len \!= 0，因此跳过对 dest 的写入。声明的返回类型不同。待比作品为 void \*（指针），历史作品为 void。
  - 两侧均有 3 个形参。函数体均包含循环及递增、递减或累加操作。
  - 待比作品 · mit\_xv6 · kernel/string\.c:30–51 · 源码已核验
    函数定义覆盖 22 行。同时出现递增和递减指针的复制语句。
  - 历史作品 · 2021\_oskernel404 · libs/string\.c:29–39 · 源码已核验
    函数定义覆盖 11 行。第一个循环正常退出时 len 已为 0，紧接着的第二个循环仍要求 len \!= 0，因此跳过对 dest 的写入。
  - 固定样本实测 · 8 组中有 6 组输出不同
    表中输出为复制后的整个缓冲区。两侧对同址复制的结果一致，其余样本中只有一侧改变了目标字节。
    两侧函数定义的哈希与固定样本一致。下表来自独立编译的主机测试，未运行上传代码或完整内核。结果只适用于所列输入、类型和编译选项。
    gcc\.EXE \(Rev6, Built by MSYS2 project\) 16\.2\.0 · x86\_64\-w64\-mingw32 · \-std=c11 \-O0 \-fno\-builtin
    待比侧样本 fa2ddcb7ca87 · 历史侧样本 8ffb40159500

    | char 类型 | 输入条件 | 待比侧 | 历史侧 |
    | --- | --- | --- | --- |
    | 有符号 | ABCDEF，偏移 0 → 4，复制 2 字节 | ABCDAB | ABCDEF **不同** |
    | 有符号 | ABCDEF，偏移 0 → 1，复制 4 字节 | AABCDF | ABCDEF **不同** |
    | 有符号 | ABCDEF，偏移 1 → 0，复制 4 字节 | BCDEEF | ABCDEF **不同** |
    | 有符号 | ABCDEF，偏移 1 → 1，复制 3 字节 | ABCDEF | ABCDEF |
    | 无符号 | ABCDEF，偏移 0 → 4，复制 2 字节 | ABCDAB | ABCDEF **不同** |
    | 无符号 | ABCDEF，偏移 0 → 1，复制 4 字节 | AABCDF | ABCDEF **不同** |
    | 无符号 | ABCDEF，偏移 1 → 0，复制 4 字节 | BCDEEF | ABCDEF **不同** |
    | 无符号 | ABCDEF，偏移 1 → 1，复制 3 字节 | ABCDEF | ABCDEF |


## 架构

| 维度 | 待比作品 | 历史作品 | 状态 |
| --- | --- | --- | --- |
| 目标架构 | RISC\-V | RISC\-V64 | 架构家族一致，位宽信息待确认 |
| 基础内核 | 未知 | 未知 | 证据不足 |
| 语言 | C | C | 一致 |

## 模块

| 类别 | 待比作品函数 | 历史作品函数 |
| --- | --- | --- |
| 体系架构 | — | 88 |
| 设备驱动 | 16 | 74 |
| 文件系统 | 52 | 96 |
| 头文件 | — | 31 |
| init | — | 3 |
| 中断处理 | 14 | 19 |
| 内核 | 56 | 52 |
| 基础库 | — | 21 |
| 内存管理 | 24 | 55 |
| 进程调度 | 37 | 68 |
| 测试与示例 | — | 1 |
| tiny\_libc | — | 15 |
| tools | — | 11 |
| 用户空间 | — | 11 |

## 开发历史

| 统计 | 待比作品 | 历史作品 |
| --- | --- | --- |
| 提交记录 | 150 | 244 |
| 最早日期 | 2024\-11\-13T15:25:23\-05:00 | 2020\-10\-15T13:38:35\+00:00 |
| 最近日期 | 2026\-11\-05T08:38:31\-08:00 | 2021\-08\-21T02:12:54\-07:00 |
| 记录中的增加行数 | 4209 | 3888399 |
| 记录中的删除行数 | 3132 | 3234496 |


### MIT xv6 RISC\-V 的代表提交

范围为整个仓库从固定提交沿第一父提交回溯的最近 150 条以内记录。

按提交时间抽取的源码变更，增删行数对应所列文件。

- 2024\-11\-13 · f8a26e9fd3df52cbabb6948a55aea5c1e9abdd11 · kernel/file\.c（+0 / −2）
- 2026\-05\-19 · f8973b5453aae0096261e51228f90efe37193307 · kernel/syscall\.c（+1 / −1）
- 2026\-11\-05 · ffe25cbdc831aaad2aca3afa5405075b0d4c3169 · user/usertests\.c（+26 / −0）


### OSKernel2021\-404 的代表提交

按提交时间抽取的源码变更，增删行数对应所列文件。

- 2020\-10\-15 · a72d8d22f2bbf5724761bdb24e7a8e685b1a64fa · libs/printk\.c（+258 / −0）
- 2021\-05\-29 · 9a3d5a6878658534193cbfe80041b4d02e0d0da6 · kernel/fat32/fat32\.c（+8 / −2）
- 2021\-08\-21 · 5fa3f10325a70ee47bae69933e24bb9a3d2cb244 · kernel/user\_programs\.c（+1 / −1）

