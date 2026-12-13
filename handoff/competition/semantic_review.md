# 同名函数语义复核

复核对象为 [系统验收比对报告](examples/comparison.html) 中列出的 8 组函数。依据两个固定 Git 提交的函数体、被调用的辅助函数和代表性调用点进行静态检查。

| 项目 | 固定提交 |
| --- | --- |
| MIT xv6 RISC-V | `fa2ddcb7ca87a77af579380a6eafd5aff163b44f` |
| OSKernel2021-404 | `8ffb4015950058f318d91c327789c05fb51fe02f` |

**当前报告列出 8 对函数。** 源码可用来解释它们各自的职责和边界。例如 `alloc3_desc` 的成功路径和失败回滚流程相近，`memmove` 在非零长度时对目标缓冲区的写入行为则有明确差异。

| 函数 | 共同职责 | 关键差异 | 函数源码（xv6 / OSKernel2021-404） |
| --- | --- | --- | --- |
| `virtio_disk_rw` | 用请求头、数据、状态三个描述符提交同步磁盘读写，等待完成后回收描述符 | xv6 将块号转换为扇区号，每次传输 1024 字节，用磁盘锁和缓冲区等待通道。OSKernel2021-404 直接取扇区号，每次传输 512 字节，用 `fileop_queue` 阻塞。 | `kernel/virtio_disk.c:215–298` / `drivers/sdcard/virtio_disk.c:175–260` |
| `alloc3_desc` | 逐个申请三个描述符，失败时回滚已申请项并返回 `-1`，成功返回 `0` | 双方的分配顺序和返回值一致。回滚调用的 `free_desc` 清理字段和唤醒等待者的方式有差异。 | `kernel/virtio_disk.c:201–213` / `drivers/sdcard/virtio_disk.c:161–173` |
| `free_chain` | 沿 `NEXT` 遍历并释放描述符链 | xv6 先保存 `flags` 和 `next`，随后释放会清零这两个字段。OSKernel2021-404 的释放只清描述符的地址字段，随后仍可读取 `flags` 和 `next`。二者的唤醒方式也有差异。 | `kernel/virtio_disk.c:185–197` / `drivers/sdcard/virtio_disk.c:149–159` |
| `virtio_disk_init` | 检查设备、协商特性并配置队列 0 | xv6 要求 MMIO 版本 2，分配三块队列页，分别登记地址并设置 `QUEUE_READY`。OSKernel2021-404 要求版本 1，用对齐的静态连续内存和 `QUEUE_PFN`。 | `kernel/virtio_disk.c:61–153` / `drivers/sdcard/virtio_disk.c:53–117` |
| `virtio_disk_intr` | 消费已完成队列，清除缓冲区忙标志并唤醒等待者 | xv6 持锁并先确认中断，以请求的缓冲区为唤醒通道，使用递增的已消费索引。OSKernel2021-404 在处理完成项后确认中断，以取模索引推进并唤醒 `fileop_queue` 队首。 | `kernel/virtio_disk.c:300–333` / `drivers/sdcard/virtio_disk.c:262–283` |
| `kfree` | 归还页给内存管理器 | xv6 校验地址，以 `1` 填充页并立即放回空闲链表。OSKernel2021-404 先减少共享引用计数，减到零才回收，特定脏文件映射页会写回。 | `kernel/kalloc.c:46–63` / `kernel/mm/mm.c:444–447` |
| `memcmp` | 逐字节比较两段内存，在首个不同字节处返回差值 | xv6 通过无符号的 `uchar` 读取字节。OSKernel2021-404 通过普通 `char` 读取字节。若目标编译配置将 `char` 解释为有符号类型，高位为 1 的字节可能改变比较结果的符号。 | `kernel/string.c:14–28` / `libs/string.c:19–27` |
| `memmove` | 两个同名接口均以源地址、目标地址和长度为参数 | xv6 按内存区间是否重叠选择复制方向，并返回目标指针。OSKernel2021-404 的第一个循环把 `len` 减到 0，第二个循环因此跳过，非零长度时也没有执行写入目标缓冲区的语句。其返回类型为 `void`。 | `kernel/string.c:30–51` / `libs/string.c:29–39` |

## 固定样本的运行结果

| 条件 | MIT xv6 | OSKernel2021-404 |
| --- | --- | --- |
| `memmove` 将 `ABCDEF` 的前 4 个字节复制到偏移 1 | `AABCDF` | `ABCDEF` |
| `memcmp` 比较 `0x80` 和 `0x00`，普通 `char` 有符号 | `128` | `-128` |
| 同一输入，普通 `char` 无符号 | `128` | `128` |

表中列出 3 个代表条件。完整记录有 20 组，8 组出现差异。测试分别观察整个缓冲区或函数返回值。在 [HTML 报告](examples/comparison.html) 中展开“固定样本实测”可看到编译选项和全部输入。上述结果限于选定的函数定义、输入和编译环境。[复现步骤](../../README.md#复现固定函数的主机测试)

## 早期报告的补充案例

以下两对来自早期报告。上表覆盖当前导出的全部 8 对。

| 函数 | 共同职责 | 关键差异 | 函数源码（xv6 / OSKernel2021-404） |
| --- | --- | --- | --- |
| `freeproc` | 清理进程资源 | xv6 在父进程回收或创建失败时释放陷阱帧和用户页表，将进程槽置为 `UNUSED`。OSKernel2021-404 在退出路径置 `TASK_EXITED`，释放页、内核栈和文件描述符。PCB 是否可重用还取决于是否已脱离父进程。 | `kernel/proc.c:155–171` / `kernel/sched/sched.c:160–168` |
| `kalloc` | 申请一页 4 KiB 内存 | xv6 从带锁空闲链表取页，空闲页耗尽时立即返回空指针，成功时以 `5` 填充。OSKernel2021-404 通过 `allocPage` 在无空闲页时阻塞并调度，恢复后重试。 | `kernel/kalloc.c:68–82` / `kernel/mm/mm.c:439–442` |

## 辅助源码位置

- xv6 的磁盘块大小定义在 `kernel/fs.h:5`，读写调用在 `kernel/bio.c:90–112`。描述符分配和释放在 `kernel/virtio_disk.c:155–182`，等待和唤醒在 `kernel/proc.c:545–592`。
- OSKernel2021-404 的扇区大小定义在 `drivers/sdcard/include/buf.h:6`，读写调用在 `drivers/sdcard/disk.c:16–27`。描述符分配和释放在 `drivers/sdcard/virtio_disk.c:119–146`，等待队列的操作在 `kernel/sched/sched.c:237–254`。
- OSKernel2021-404 的 `allocPage`、`freePage` 和引用计数处理见 `kernel/mm/mm.c:45–75,99–144`，页大小见 `arch/riscv/include/pgtable.h:15–16`。
- xv6 的进程清理调用点见 `kernel/proc.c:128–140,324–401`。OSKernel2021-404 的退出回收见 `kernel/sched/sched.c:317–359`，释放内核栈见 `kernel/mm/mm.c:242–273`，PCB 重用条件见 `include/os/sched.h:402–416`。
