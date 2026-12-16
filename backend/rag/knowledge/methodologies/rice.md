---
id: rice
title: RICE 优先级排序
publisher: Intercom
author: Intercom Sean McBride
source_type: blog-article
source_url: https://www.intercom.com/blog/rice-simple-prioritization-for-product-managers/
attribution: 框架/方法摘要，非原文转载
provenance: secondary
note: RICE 由 Intercom 产品经理 Sean McBride 提出，此为官方博客说明
---
# RICE 优先级框架

## 概述

RICE 是 Intercom 团队开发的特性优先级评分模型，用于在有限资源下客观排序产品功能。比"拍脑袋"或"谁嗓门大"更系统。

## 四个维度

### Reach（覆盖范围）
在给定时间内，有多少用户会受到这个功能的影响？
- 用具体数字：用户数、事件数
- 例："5000 个用户/月"或"占 DAU 的 15%"

### Impact（影响程度）
对每个用户的正面影响有多大？
- 评分标准：
  - 3 = 巨大影响（用户会因为这个功能而付费/留下）
  - 2 = 高影响
  - 1 = 中等影响
  - 0.5 = 低影响
  - 0.25 = 极低影响

### Confidence（信心程度）
你对自己的估算有多大的把握？
- 100% = 有数据支撑的高置信度
- 80% = 有定量数据但有噪音
- 50% = 有定性数据/用户反馈
- 20% = 纯粹的猜测/直觉

### Effort（投入成本）
需要多少人月的工程、设计、产品资源？
- 用"人月"或"人周"为单位
- 包括所有职能的投入（不只是开发）

## 计算公式

```
RICE Score = (Reach × Impact × Confidence) / Effort
```

分数越高，优先级越高。

## 为什么 RICE 好用

1. **防止 HiPPO（最高薪者的意见）**主导决策 —— 用数据说话
2. **让取舍可视化** —— 当有人说"再做一个功能"时，可以问"它替换哪个？"
3. **信心维度**迫使团队诚实 —— "我们是猜的"vs"我们有数据"

## RICE 的局限性

- 不适用于探索性/创新性工作（影响力无法估算）
- 可能让团队偏向短期、可衡量的功能
- 需要根据业务阶段调整维度权重（早期产品应该降低 Effort 的权重）
