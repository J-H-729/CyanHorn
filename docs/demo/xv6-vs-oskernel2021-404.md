# xv6\-kernel\-fa2ddcb 与 OSKernel2021\-404

- 历史候选 5 个
- 函数配对 8 组，其中 8 组待人工复核
- 源码引用已核验 16 / 16 处
- xv6\-kernel\-fa2ddcb 固定提交：`a31251ee46aa5eb97d776a029d92e4ec3b124ee3`
- OSKernel2021\-404 固定提交：`8ffb4015950058f318d91c327789c05fb51fe02f`

## 历史候选排名

检索词 **C RISC\-V memory kalloc scheduler filesystem**。BM25 得分越高，作品与本次检索词越相关。

| 排名 | 历史作品 | 固定提交 | BM25 得分 | 对照 |
| --- | --- | --- | --- | --- |
| 1 | OSKernel2021\-404 | `8ffb4015950058f318d91c327789c05fb51fe02f` | 3.68 | 本次对照 |
| 2 | OSKernel2022\-X | `6c6b40220728fa968997217992a4a63ce56474c7` | 3.24 |  |
| 3 | NighthawkOS | `db76d0767aaf6697364aab7508b4593bce2b345b` | 2.43 |  |
| 4 | FTL OS | `f3f76b6b72001972834d429bd0f90cbc0e612a7e` | 2.40 |  |
| 5 | Titanix | `b7dfb82d58446e1f499a3fa51d6f118348d00f9c` | 2.27 |  |


## 函数与源码证据

源码核验检查固定提交中的文件、函数、行号和内容哈希。同模块同名的函数还需人工判断行为是否相同。

两个索引共有 0 个不同的函数哈希值。模块按路径归类。

- virtio\_disk\_rw · 同模块同名 · 待人工复核
  - 待比作品 · upload\_a31251ee46aa5eb9 · kernel/virtio\_disk\.c:215–298 · 源码已核验
  - 历史作品 · 2021\_oskernel404 · drivers/sdcard/virtio\_disk\.c:175–260 · 源码已核验
- alloc3\_desc · 同模块同名 · 待人工复核
  - 待比作品 · upload\_a31251ee46aa5eb9 · kernel/virtio\_disk\.c:201–213 · 源码已核验
  - 历史作品 · 2021\_oskernel404 · drivers/sdcard/virtio\_disk\.c:161–173 · 源码已核验
- free\_chain · 同模块同名 · 待人工复核
  - 待比作品 · upload\_a31251ee46aa5eb9 · kernel/virtio\_disk\.c:185–197 · 源码已核验
  - 历史作品 · 2021\_oskernel404 · drivers/sdcard/virtio\_disk\.c:149–159 · 源码已核验
- virtio\_disk\_init · 同模块同名 · 待人工复核
  - 待比作品 · upload\_a31251ee46aa5eb9 · kernel/virtio\_disk\.c:61–153 · 源码已核验
  - 历史作品 · 2021\_oskernel404 · drivers/sdcard/virtio\_disk\.c:53–117 · 源码已核验
- virtio\_disk\_intr · 同模块同名 · 待人工复核
  - 待比作品 · upload\_a31251ee46aa5eb9 · kernel/virtio\_disk\.c:300–333 · 源码已核验
  - 历史作品 · 2021\_oskernel404 · drivers/sdcard/virtio\_disk\.c:262–283 · 源码已核验
- kfree · 同模块同名 · 待人工复核
  - 待比作品 · upload\_a31251ee46aa5eb9 · kernel/kalloc\.c:46–63 · 源码已核验
  - 历史作品 · 2021\_oskernel404 · kernel/mm/mm\.c:444–447 · 源码已核验
- freeproc · 同模块同名 · 待人工复核
  - 待比作品 · upload\_a31251ee46aa5eb9 · kernel/proc\.c:155–171 · 源码已核验
  - 历史作品 · 2021\_oskernel404 · kernel/sched/sched\.c:160–168 · 源码已核验
- kalloc · 同模块同名 · 待人工复核
  - 待比作品 · upload\_a31251ee46aa5eb9 · kernel/kalloc\.c:68–82 · 源码已核验
  - 历史作品 · 2021\_oskernel404 · kernel/mm/mm\.c:439–442 · 源码已核验

## 架构

| 维度 | 待比作品 | 历史作品 | 状态 |
| --- | --- | --- | --- |
| 目标架构 | 未知 | 未知 | 证据不足 |
| 基础内核 | 未知 | 未知 | 证据不足 |
| 语言 | C | 未知 | 证据不足 |

## 模块

| 类别 | 待比作品函数 | 历史作品函数 |
| --- | --- | --- |
| architecture | — | 88 |
| drivers | 16 | 74 |
| filesystem | 52 | 4 |
| include | — | 37 |
| init | — | 3 |
| interrupts | 14 | 19 |
| kernel | 56 | 127 |
| libs | — | 21 |
| memory | 24 | 59 |
| process | 37 | 68 |
| tests | — | 1 |
| tiny\_libc | — | 22 |
| tools | — | 11 |
| user | — | 11 |

## 开发历史

| 统计 | 待比作品 | 历史作品 |
| --- | --- | --- |
| 提交记录 | 0 | 244 |
| 最早日期 | None | 2020\-10\-15T13:38:35\+00:00 |
| 最近日期 | None | 2021\-08\-21T02:12:54\-07:00 |
| 记录中的增加行数 | 0 | 3888399 |
| 记录中的删除行数 | 0 | 3234496 |
