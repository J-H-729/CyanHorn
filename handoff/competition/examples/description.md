# OSKernel2021\-404 · 项目描述

固定提交 `8ffb4015950058f318d91c327789c05fb51fe02f`　目标架构 RISC\-V64

项目记录的目标架构为 RISC\-V64。项目元数据记录的语言有C。

模型从已核实的中文事实中选取

## 内核结构

| 模块（按路径归类） | 索引函数数 | 涉及文件数 |
| --- | ---: | ---: |
| 体系架构 | 88 | 6 |
| 设备驱动 | 74 | 9 |
| 文件系统 | 4 | 2 |
| 头文件 | 37 | 8 |
| init | 3 | 1 |
| 中断处理 | 19 | 3 |
| 内核 | 127 | 26 |
| 基础库 | 21 | 2 |
| 内存管理 | 59 | 7 |
| 进程调度 | 68 | 7 |
| 测试 | 1 | 1 |
| tiny\_libc | 22 | 4 |
| tools | 11 | 2 |
| 用户空间 | 11 | 2 |

## 关键函数与调用

### find\_swap\_page\_kva

kernel/mm/mm\.c:485–585 · 定义已核验 · 索引关联调用 65 次（含调用和被调用）。

函数定义覆盖 101 行。

- 第 490 行 · if \(get\_attribute\(\*ptr1,\_PAGE\_PRESENT\) &amp;&amp; get\_attribute\(\*ptr1,\_PAGE\_USER\)\)\{
- 第 493 行 · PTE \*ptr2 = pa2kva\(get\_pfn\(\*ptr1\) &lt;&lt; NORMAL\_PAGE\_SHIFT\) \+ j\*sizeof\(PTE\);
- 第 577 行 · return pa2kva\(get\_pfn\(\*ptr3\) &lt;&lt; NORMAL\_PAGE\_SHIFT\);


### fat32\_renameat2

kernel/fat32/file\.c:5–154 · 定义已核验 · 索引关联调用 51 次（含调用和被调用）。

函数定义覆盖 150 行。

- 第 11 行 · assert\(olddirfd == AT\_FDCWD\);
- 第 16 行 · handle\_windows\_switch\_line\(oldpath\);
- 第 150 行 · kfree\(buf\);

- 静态索引 · 第 16 行 → handle\_windows\_switch\_line（kernel/fat32/utils\.c:1052）
- 静态索引 · 第 20 行 → parse\_filepath\_init（kernel/fat32/utils\.c:1065）

### do\_exec

kernel/sched/exec\.c:89–229 · 定义已核验 · 索引关联调用 48 次（含调用和被调用）。

函数定义覆盖 141 行。

- 第 93 行 · if \(\!strcmp\(argv\[1\], "lat\_ctx"\)\)\{
- 第 110 行 · ptr\_t kernel\_stack = allocPage\(\) \+ NORMAL\_PAGE\_SIZE; /\* just 1 page \*/
- 第 226 行 · do\_scheduler\(\);

- 静态索引 · 第 110 行 → allocPage（kernel/mm/mm\.c:99）
- 静态索引 · 第 113 行 → init\_pcb\_exec（kernel/sched/init\.c:75）

### handle\_pgfault

kernel/irq/irq\.c:107–212 · 定义已核验 · 索引关联调用 46 次（含调用和被调用）。

函数定义覆盖 106 行。

- 第 113 行 · do\_rt\_sigreturn\(\);
- 第 116 行 · handle\_other\(regs,stval,cause\);
- 第 210 行 · do\_kill\(current\_running\-&gt;tid, SIGSEGV\);

- 静态索引 · 第 113 行 → do\_rt\_sigreturn（kernel/sched/signal\.c:38）
- 静态索引 · 第 116 行 → handle\_other（kernel/irq/irq\.c:221）

### fat32\_openat

kernel/fat32/fat32\.c:82–221 · 定义已核验 · 索引关联调用 40 次（含调用和被调用）。

函数定义覆盖 140 行。

- 第 85 行 · log\(0, "fd:%d path:%s, len:%d, flags:%lx %d", fd, path\_const, strlen\(path\_const\), flags, flags &amp; O\_CREAT\);
- 第 96 行 · handle\_windows\_switch\_line\(path\);
- 第 217 行 · kfree\(buf\);

- 静态索引 · 第 96 行 → handle\_windows\_switch\_line（kernel/fat32/utils\.c:1052）
- 静态索引 · 第 133 行 → parse\_filepath\_init（kernel/fat32/utils\.c:1065）

### map\_page

arch/riscv/kernel/boot\.c:35–60 · 定义已核验 · 索引关联调用 10 次（含调用和被调用）。

函数定义覆盖 26 行。

- 第 41 行 · if \(\!get\_attribute\(\*ptr,\_PAGE\_PRESENT\)\)
- 第 43 行 · alloc\_page\(\);
- 第 59 行 · set\_attribute\(ptr,\_PAGE\_PRESENT\|\_PAGE\_ACCESSED\|\_PAGE\_DIRTY\|\_PAGE\_READ\|\_PAGE\_WRITE\|\_PAGE\_EXEC\);

- 静态索引 · 第 43 行 → alloc\_page（arch/riscv/kernel/boot\.c:16）

### get\_elf\_file

kernel/user\_programs\.c:2856–2866 · 定义已核验 · 索引关联调用 4 次（含调用和被调用）。

函数定义覆盖 11 行。

- 第 2859 行 · if \(strcmp\(elf\_files\[i\]\.file\_name,file\_name\) == 0\) \{


### read\_ring\_buffer

include/os/ring\_buffer\.h:57–77 · 定义已核验 · 索引关联调用 6 次（含调用和被调用）。

函数定义覆盖 21 行。

- 第 59 行 · int32\_t len = min\(ring\_buffer\_used\(rbuf\), size\);
- 第 64 行 · memcpy\(buf, rbuf\-&gt;buf \+ rbuf\-&gt;head, right\);
- 第 74 行 · assert\(0\);

- 静态索引 · 第 59 行 → ring\_buffer\_used（include/os/ring\_buffer\.h:32）


## 开发历史

收录 244 条提交记录（2020-10-15 至 2021-08-21），其中 244 条有差异明细。

按提交时间抽取的源码变更，增删行数对应所列文件。

- 2020\-10\-15 · a72d8d22f2bbf5724761bdb24e7a8e685b1a64fa · libs/printk\.c（+258 / −0）
- 2021\-05\-29 · 9a3d5a6878658534193cbfe80041b4d02e0d0da6 · kernel/fat32/fat32\.c（+8 / −2）
- 2021\-08\-21 · 5fa3f10325a70ee47bae69933e24bb9a3d2cb244 · kernel/user\_programs\.c（+1 / −1）

