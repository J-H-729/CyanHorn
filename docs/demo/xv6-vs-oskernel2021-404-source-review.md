# xv6 与 OSKernel2021-404 的函数配对复核

这份复核读取了原演示的 8 对函数及其直接调用的辅助函数。xv6 源码来自上游提交 `fa2ddcb7ca87a77af579380a6eafd5aff163b44f`，原 ZIP 归档在演示中生成的本地快照提交为 `a31251ee46aa5eb97d776a029d92e4ec3b124ee3`。OSKernel2021-404 对应 A7.2 固定提交 `8ffb4015950058f318d91c327789c05fb51fe02f`。[原始演示报告](xv6-vs-oskernel2021-404.md)

| 配对 | xv6 源码 | OSKernel2021-404 源码 | 固定源码核对结论 |
| --- | --- | --- | --- |
| `virtio_disk_rw` | `kernel/virtio_disk.c:215–298` | `drivers/sdcard/virtio_disk.c:175–260` | 都组装三个描述符并等待块请求完成。xv6 从 `blockno` 换算扇区，以 `vdisk_lock` 和睡眠/唤醒协调请求。404 直接用 `sectorno`，对请求头和缓冲区调用 `kva2pa`，通过 `fileop_queue` 阻塞。 |
| `alloc3_desc` | `kernel/virtio_disk.c:201–213` | `drivers/sdcard/virtio_disk.c:161–173` | 函数体的循环和返回契约一致。成功获取三个槽位时返回 `0`。中途失败时回收已取得的槽位，返回 `-1`。底层 `free_desc` 采用各自的唤醒机制。 |
| `free_chain` | `kernel/virtio_disk.c:185–197` | `drivers/sdcard/virtio_disk.c:149–159` | 都沿 `VRING_DESC_F_NEXT` 回收描述符链。xv6 在调用 `free_desc` 前保存 `flags` 和 `next`。404 在回收当前槽位后读取这两个字段，其回收函数当前保留这两个字段。404 的回收函数通过 `do_unblock` 唤醒队列项，xv6 按描述符空闲等待通道唤醒。 |
| `virtio_disk_init` | `kernel/virtio_disk.c:61–153` | `drivers/sdcard/virtio_disk.c:53–117` | 都校验设备并设置队列。xv6 要求 MMIO 版本 `2`，分配三块队列内存并分别写入地址寄存器。404 要求版本 `1`，使用预留的 `disk.pages` 和 `QUEUE_PFN`。 |
| `virtio_disk_intr` | `kernel/virtio_disk.c:300–333` | `drivers/sdcard/virtio_disk.c:262–283` | 都消费已用描述符并清除缓冲区的 `disk` 标记。xv6 在锁内先确认中断，按缓冲区唤醒。404 循环处理完队列后确认中断，并通过 `fileop_queue` 唤醒。 |
| `kfree` | `kernel/kalloc.c:46–63` | `kernel/mm/mm.c:444–447`、`:119–144` | 都把物理页交回分配器。xv6 检查地址、填充字节 `1`，随后在锁内将页面放回空闲链。404 将回收委托给 `freePage`，通过页节点表执行回收，并在相应分支中选择一个等页进程唤醒。 |
| `freeproc` | `kernel/proc.c:155–171` | `kernel/sched/sched.c:160–168` | 都回收进程资源。xv6 释放 trapframe 和页表，清理进程字段后设为 `UNUSED`。404 标记 `TASK_EXITED`，调用 `free_all_pages` 和 `free_all_fds`，并把 PCB 加入 `available_queue`。 |
| `kalloc` | `kernel/kalloc.c:68–82` | `kernel/mm/mm.c:439–442`、`:99–116` | 都提供单页分配入口。xv6 在锁内取页，空闲链为空时返回空指针。404 的 `allocPage` 会在空闲链为空时把当前任务加入 `waitPageList`，进入调度后重试。 |

8 对函数均核对了共同用途。`alloc3_desc` 的本地控制流相同，其余 7 对有可定位的实现差异。以上是固定源码的静态复核，设备时序、并发与运行行为仍待动态验证。自动生成报告中的 `needs_review` 继续表示候选配对需要复核。

固定源码入口见 [xv6 上游提交](https://github.com/mit-pdos/xv6-riscv/tree/fa2ddcb7ca87a77af579380a6eafd5aff163b44f) 和 [OSKernel2021-404 上游提交](https://gitlab.eduxiji.net/HappyEric/oskernel2021-404/-/tree/8ffb4015950058f318d91c327789c05fb51fe02f)。上游无法访问时，可从成员 A 提供的 `repos/2021_oskernel404.git` 按上述提交读取。
