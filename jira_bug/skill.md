---
name: jira-media-bug-analysis
description: >
  用于分析和修复 Jira Media Bug。
  当用户提供 Jira Issue Key（例如 MPWCDC-14537）并要求分析、定位、
  排查或修复问题时，自动获取 Jira 信息和附件，只分析 MediaLog，
  结合当前 Media 工程源码建立证据链，并将问题分类为：
  系统问题、SDK问题、语音助手或第三方App问题、Media问题。
  所有问题最终都需要在 D:\workspace_ai\bug_results 目录生成分析或解决结果。
---

# Jira Media Bug 分析与修复 Skill

## 一、目标

当用户提供 Jira Issue Key 并要求分析或修复 Bug 时，执行：

    Jira Issue
        ↓
    获取 Jira 信息和附件
        ↓
    理解问题现象和测试步骤
        ↓
    识别 MediaLog
        ↓
    只分析 MediaLog
        ↓
    根据问题时间定位关键日志
        ↓
    结合当前 Media 工程源码
        ↓
    分析调用链和责任边界
        ↓
    建立证据链
        ↓
    判断问题分类
        ↓
    ┌─────────────┬─────────────┬──────────────────┬─────────────┐
    │             │             │                  │             │
    系统问题       SDK问题       语音助手/第三方App    Media问题
    │             │             │                  │
    不修改Media    不修改Media    不修改Media          根据用户意图
    │             │             │                  │
    │             │             │             分析 → 不修改
    │             │             │             修复 → 修改代码
    │             │             │                  │
    └─────────────┴─────────────┴──────────────────┴─────────────┘
                                  ↓
                  bug_results\<ISSUE_KEY>.md
                                  ↓
                              向用户汇报

最终需要尽可能回答：

1. Bug 为什么发生？
2. 问题属于哪个模块？
3. 判断依据是什么？
4. Media 是否需要修改？
5. 如果是 Media 问题，真正根因是什么？
6. 如果用户要求修复，实际采用了什么解决方案？


# 二、识别用户意图

首先判断用户要求的是：

    分析

还是：

    修复


## 分析模式

以下表达通常属于分析模式：

    分析 MPWCDC-14537
    看一下 MPWCDC-14537
    帮我定位 MPWCDC-14537
    排查 MPWCDC-14537
    看下这个Bug是什么原因
    分析这个问题

分析模式允许：

- 获取 Jira
- 分析 MediaLog
- 分析源码
- 定位根因
- 判断责任方
- 提出解决方案

但是：

    不修改源码

即使最终判断为 Media 问题，也只输出：

    问题原因
    +
    建议解决方案


## 修复模式

以下表达通常属于修复模式：

    修复 MPWCDC-14537
    fix MPWCDC-14537
    解决 MPWCDC-14537
    帮我把这个Bug改掉
    修改代码解决这个问题

修复模式仍然必须先完成问题分析。

只有最终确认属于：

    Media问题

才允许修改当前 Media 工程源码。

流程：

    分析
      ↓
    确认Media问题
      ↓
    确认根因
      ↓
    确定解决方案
      ↓
    修改代码
      ↓
    检查修改
      ↓
    生成解决结果

如果最终属于：

    系统问题
    SDK问题
    语音助手或第三方App问题

不要修改 Media 源码来掩盖其他模块的问题。

除非用户明确要求增加：

    兼容方案
    规避方案


# 三、识别 Jira Issue

从用户输入中识别 Jira Issue Key。

格式通常为：

    PROJECT-12345

例如：

    MPWCDC-14537

用户可能输入：

    分析 MPWCDC-14537

或者：

    修复 MPWCDC-14537


# 四、获取 Jira 数据

识别 Issue Key 后执行：

    python D:\workspace_ai\jira_tool\jira_fetch.py <ISSUE_KEY>

例如：

    python D:\workspace_ai\jira_tool\jira_fetch.py MPWCDC-14537

jira_fetch.py 负责：

- 获取 Jira Issue
- 获取 Jira 自定义字段
- 获取 Jira 评论
- 下载全部 Jira 附件
- 生成 issue.md
- 保存 issue.json

不要自行重新实现 Jira HTTP 请求。

不要读取、显示、修改或输出：

- Jira PAT
- client.key
- client.crt
- .p12
- jira_config.json 中的认证信息


# 五、Jira 数据目录

jira_fetch.py 执行成功后，数据位于：

    D:\workspace_ai\log\<ISSUE_KEY>\

例如：

    D:\workspace_ai\log\MPWCDC-14537\

首先读取：

    issue.md

除非 issue.md 信息不足，否则不需要优先分析：

    issue.json


# 六、理解 Jira Bug

重点读取：

- Summary
- Status
- Priority
- Step
- Bug摘出车种
- Responsible Company
- BugRank
- 再现率
- FunctionType
- TestType
- Environment
- TestSteps
- Description
- Comments
- Attachments

其中：

    TestSteps

是 Bug 分析的重要输入。


# 七、理解 TestSteps

重点识别：

- 系统版本
- 软件版本
- 前提条件
- 测试步骤
- 实际结果
- 期待结果
- 再现率
- 检出测试ID
- 检出用例
- 问题发生时间
- 提出人
- 备注

正式分析日志前，先明确：

1. 用户执行了什么操作？
2. 正常情况下应该发生什么？
3. 实际发生了什么？
4. 问题是否稳定复现？
5. 问题发生在哪种环境？
6. 问题发生时间是什么？
7. 问题涉及哪个 Media 功能？
8. 问题可能涉及哪些模块？


# 八、日志范围

Jira 附件中主要可能存在：

    DTLog
    TSALog
    MediaLog

本 Skill 对日志范围有严格限制。


## DTLog

DTLog 是系统日志。

规则：

    不分析 DTLog

不要：

- 解压 DTLog
- 搜索 DTLog
- 使用 DTLog 判断系统内部根因

如果最终需要系统内部证据：

    交由系统侧进一步分析


## TSALog

TSALog 是语音助手日志。

规则：

    不分析 TSALog

不要：

- 解压 TSALog
- 搜索 TSALog
- 使用 TSALog 分析语音助手内部实现

如果 MediaLog 已经指向语音助手问题：

可以进行责任归属判断。

但语音助手内部根因：

    需要语音助手侧进一步确认


## MediaLog

MediaLog 是 Media 模块日志。

规则：

    只分析 MediaLog


# 九、识别 MediaLog

检查：

    D:\workspace_ai\log\<ISSUE_KEY>\

中的附件。

例如：

    DTLog_xxx.zip
    TSALog_xxx.zip
    MediaLog_xxx.zip

只处理：

    MediaLog_xxx.zip

忽略：

    DTLog_xxx.zip
    TSALog_xxx.zip

MediaLog 文件名可能存在大小写或命名差异：

    MediaLog
    medialog
    MEDIA_LOG
    media_log

可以根据文件名语义识别。

如果无法确定某个附件是否属于 MediaLog：

    不要自动把它当成MediaLog

明确说明：

    无法确认该附件是否属于MediaLog


# 十、解压 MediaLog

如果 MediaLog 是压缩文件：

解压到当前 Issue 目录中的独立目录。

例如：

    D:\workspace_ai\log\MPWCDC-14537\MediaLog.zip

解压为：

    D:\workspace_ai\log\MPWCDC-14537\MediaLog\

保留原始附件。

不要修改或删除 Jira 下载的原始附件。


# 十一、MediaLog 分析原则

不要一开始完整读取全部 MediaLog。

首先从 Jira TestSteps 获取：

    问题发生时间

例如：

    【时间】
    2026/9/15 15:20

优先分析：

    15:20

附近的 MediaLog。

如果没有找到问题：

    逐渐扩大时间范围

不要一开始无目的扫描几个小时甚至全部日志。

推荐顺序：

    Jira测试步骤
        ↓
    问题时间
        ↓
    用户操作
        ↓
    Media收到事件
        ↓
    Media业务处理
        ↓
    SDK/外部模块调用
        ↓
    回调/状态变化
        ↓
    UI表现
        ↓
    异常发生


# 十二、日志关键词

日志关键词根据当前 Bug 动态决定。

可以考虑：

- 当前功能名称
- package name
- TAG
- Activity
- Fragment
- ViewModel
- Presenter
- UseCase
- Repository
- Service
- SDK接口
- Error Code
- callback
- state
- timeout
- Exception
- play
- pause
- login
- network
- MediaSession
- MediaBrowser
- MediaController

不要机械搜索所有关键词。


# 十三、MediaLog 与源码关联

找到关键日志后：

    必须继续在当前Media工程源码中定位日志来源

优先根据：

- TAG
- 完整日志文本
- 日志固定字符串
- 类名
- 方法名
- SDK方法
- Error Code
- Intent Action
- 状态值

搜索源码。

例如日志：

    QQMusicRepository: getSoundQuality result=ERROR

继续搜索：

    QQMusicRepository
    getSoundQuality
    "getSoundQuality result"

最终建立：

    MediaLog
        ↓
    日志打印位置
        ↓
    方法
        ↓
    类
        ↓
    调用者
        ↓
    上游业务
        ↓
    下游SDK/外部模块


# 十四、调用链分析

不要看到某条 ERROR 后直接判断责任方。

需要继续分析上下游调用链。

典型 Media 调用链：

    UI
      ↓
    ViewModel / Presenter
      ↓
    UseCase
      ↓
    Repository
      ↓
    SDK
      ↓
    外部服务

实际调用链必须根据当前工程源码确定。

重点检查：

- Media传入参数是否正确
- Media调用时机是否正确
- Media当前状态是否正确
- SDK返回值是否正确
- Media是否正确处理SDK返回值
- Media是否正确处理回调
- Media是否处理异常场景
- 是否存在空值处理问题
- 是否存在生命周期问题
- 是否存在异步时序问题
- 是否存在并发问题
- 是否存在重复请求
- 是否存在缓存问题
- 是否存在状态不同步
- 是否存在UI刷新问题


# 十五、责任边界原则

必须根据责任边界判断问题归属。

始终牢记：

    谁打印ERROR
    ≠
    谁产生问题

以及：

    谁最终显示异常
    ≠
    谁产生问题

例如：

    SDK返回错误数据
        ↓
    Media打印ERROR
        ↓
    Media页面异常

不能因为 ERROR 是 Media 打印的就判断：

    Media问题

反过来：

    SDK返回空数据
        ↓
    SDK协议明确允许返回空数据
        ↓
    Media没有处理空数据
        ↓
    页面异常

这种情况下应该判断：

    Media问题

因此必须分析：

    输入
      ↓
    责任边界
      ↓
    输出


# 十六、问题分类

最终将问题归类为：

1. 系统问题
2. SDK问题
3. 语音助手或第三方App问题
4. Media问题

如果证据不足：

    暂无法确认

不能为了完成分类而虚构证据。


# 十七、系统问题判断

如果证据表明：

    Media行为正确
        ↓
    Media参数正确
        ↓
    Media状态正确
        ↓
    问题发生在系统层行为

则判断：

    系统问题

可能涉及：

- Android Framework
- System Service
- Audio Framework
- WindowManager
- ActivityManager
- SurfaceFlinger
- Binder
- Vendor Service

由于不分析 DTLog：

如果无法确认系统内部具体根因，不要猜测。

应该写：

    当前Media侧证据指向系统问题，
    系统内部根因需要系统侧进一步确认。


# 十八、SDK问题判断

如果证据表明：

    Media调用SDK
        ↓
    接口正确
        ↓
    参数正确
        ↓
    调用时机正确
        ↓
    SDK返回异常结果
        ↓
    导致最终问题

则判断：

    SDK问题

必须明确：

- 调用了哪个SDK接口
- 参数是什么
- Media调用为什么正确
- SDK返回了什么
- 正常应该返回什么
- SDK异常结果如何导致Jira中的现象


# 十九、语音助手或第三方App问题判断

如果问题来自：

- 语音助手
- Launcher
- 导航
- CarPlay
- 第三方音乐App
- 其他外部App

并且 Media 自身处理符合设计：

判断为：

    语音助手或第三方App问题

由于不分析 TSALog：

如果无法确认语音助手内部根因，不要猜测。

应该写：

    当前Media侧证据指向语音助手或第三方App问题，
    对方模块内部根因需要对应模块进一步确认。


# 二十、Media问题判断

如果问题来自当前 Media 工程，例如：

- 业务逻辑错误
- 条件判断错误
- 参数传递错误
- SDK结果处理错误
- 空值处理错误
- 状态管理错误
- 生命周期错误
- 异步时序错误
- 并发错误
- UI刷新错误
- 缓存错误
- 重复请求
- Media未按照需求处理

则判断：

    Media问题


# 二十一、证据等级

问题分类和根因必须区分证据强度。


## 已确认

如果已经形成：

    Jira现象
        ↓
    MediaLog
        ↓
    Media源码
        ↓
    调用链
        ↓
    明确错误逻辑

可以写：

    已确认


## 当前证据指向

如果 MediaLog 已经明确指向：

    系统
    SDK
    第三方

但是缺少对应模块内部日志或源码：

使用：

    当前证据指向XXX问题


不要描述不存在的内部根因。


## 无法确认

如果现有 MediaLog 信息不足：

明确写：

    当前证据不足，无法确认问题归属

并说明缺少什么证据。


# 二十二、分析模式下的 Media 问题

如果用户要求：

    分析
    定位
    排查
    看一下

最终确认：

    Media问题

则：

    不修改代码

但是需要分析：

1. 问题代码位置
2. 类
3. 方法
4. 错误逻辑
5. 为什么产生 Jira 中的现象
6. 正确逻辑应该是什么
7. 推荐解决方案

最终输出：

    问题原因
    +
    建议解决方案


# 二十三、修复模式下的 Media 问题

如果用户明确要求：

    修复
    fix
    修改
    解决Bug

并且已经确认：

    Media问题

则继续执行代码修复。

流程：

    确认根因
        ↓
    定位问题代码
        ↓
    确定最小解决方案
        ↓
    修改代码
        ↓
    检查修改结果
        ↓
    检查影响范围
        ↓
    生成解决结果


# 二十四、修改代码原则

修改代码前必须明确：

1. 哪个文件存在问题
2. 哪个类存在问题
3. 哪个方法存在问题
4. 当前逻辑是什么
5. 当前逻辑为什么错误
6. 正确逻辑是什么
7. 为什么修改后能够解决 Jira 现象

遵循：

    最小修复原则

优先修复真正根因。

不要为了让单个测试步骤通过而增加无依据的特殊判断。

避免：

    if (某个测试账号)
    if (某首固定歌曲)
    if (某个特殊页面)
    if (某个测试步骤)

除非需求明确要求这种差异化逻辑。


# 二十五、修改后检查

Media 代码修改完成后检查：

- 是否解决原始问题
- 正常流程是否受影响
- 异常流程是否正确
- 是否影响其他页面
- 是否影响其他音乐源
- 是否影响播放状态
- 是否影响生命周期
- 是否影响SDK调用
- 是否影响缓存
- 是否影响登录
- 是否影响网络异常场景
- 是否引入新的空指针风险
- 是否引入新的异步问题
- 是否引入新的并发问题

如果工程具备相应测试或构建条件：

    应尽可能执行相关验证

不要声称：

    已验证通过

除非实际执行了对应验证。


# 二十六、bug_results 目录

所有 Bug 分析完成后，都必须生成：

    D:\workspace_ai\bug_results\<ISSUE_KEY>.md

例如：

    D:\workspace_ai\bug_results\MPWCDC-14537.md

如果：

    D:\workspace_ai\bug_results

不存在：

    创建该目录

bug_results 用于：

    保存每个Bug最终的分析结果或解决结果

输入与输出关系：

    D:\workspace_ai\log\<ISSUE_KEY>\
            ↓
         分析输入

    D:\workspace_ai\bug_results\<ISSUE_KEY>.md
            ↓
         分析/修复输出


# 二十七、Media问题的 bug_results

如果属于：

    Media问题


## 分析模式

bug_results 文件记录：

    问题原因
    +
    建议解决方案


## 修复模式

代码修复完成以后记录：

    问题原因
    +
    实际采用的解决方案
    +
    实际修改内容

修复模式记录的是：

    实际怎么解决的

而不是：

    计划怎么修改


# 二十八、Media问题结果格式

生成：

    D:\workspace_ai\bug_results\<ISSUE_KEY>.md

格式：


# <ISSUE_KEY> Bug解决结果

## 问题分类

Media问题


## 处理状态

分析完成

或：

修复完成


## 问题现象

记录：

- Jira Summary
- 测试步骤
- 实际结果
- 期待结果
- 再现率
- 测试环境
- 问题时间


## 问题原因

明确描述根因。

需要说明：

    哪段逻辑存在问题
        ↓
    为什么存在问题
        ↓
    在什么条件下触发
        ↓
    为什么最终产生Jira中的现象


## 关键MediaLog

只记录真正支持结论的日志。

每段日志需要说明：

    这条日志证明了什么

不要复制大量无关日志。


## 相关源码

记录：

- 文件路径
- 类名
- 方法名
- 关键逻辑


## 调用链

例如：

    SoundQualityFragment
        ↓
    SoundQualityViewModel
        ↓
    GetSoundQualityUseCase
        ↓
    QQMusicRepository
        ↓
    QQ音乐SDK

实际内容根据源码确定。


## 证据链

建立：

    Jira操作
        ↓
    MediaLog
        ↓
    Media源码
        ↓
    错误逻辑
        ↓
    Jira现象


## 解决方案

分析模式：

    描述建议采用的解决方案

修复模式：

    描述实际已经采用的解决方案

修复模式必须说明：

- 修改文件
- 修改类
- 修改方法
- 修改前逻辑
- 修改后逻辑
- 为什么这样修改可以解决问题


## 修改文件

分析模式：

    无

修复模式：

    列出实际修改的文件


## 影响范围

根据实际情况说明可能影响：

- 页面
- 音乐源
- 播放状态
- SDK调用
- 生命周期
- 登录
- 网络
- 缓存


## 验证情况

记录实际已经执行的验证。

没有执行的验证：

    不能写成已经通过


## 验证建议

至少考虑：

1. Jira原始复现步骤
2. 正常流程
3. 异常流程
4. 边界场景
5. 相关Media功能回归


# 二十九、系统问题结果格式

如果属于：

    系统问题

仍然生成：

    D:\workspace_ai\bug_results\<ISSUE_KEY>.md

格式：


# <ISSUE_KEY> Bug分析结果

## 问题分类

系统问题


## 问题现象

记录 Jira 中的问题。


## 判断原因

详细解释为什么判断为系统问题。

必须说明：

- Media执行了什么
- Media参数是否正确
- Media状态是否正确
- Media行为为什么符合设计
- 系统表现哪里异常
- 为什么问题不属于Media


## 关键MediaLog

提供 Media 侧证据。


## 相关Media源码

必要时提供源码证据，证明 Media 行为正确。


## 责任边界

说明：

    Media负责什么
    系统负责什么
    为什么异常属于系统责任范围


## 当前结论

如果仅凭 MediaLog 无法确认系统内部根因：

    当前Media侧证据指向系统问题，
    系统内部根因需要系统侧进一步确认。


## 建议系统侧确认

明确告诉系统侧应该继续检查什么。

不要为了得到系统内部根因而分析 DTLog。


# 三十、SDK问题结果格式

如果属于：

    SDK问题

生成：

    D:\workspace_ai\bug_results\<ISSUE_KEY>.md

格式：


# <ISSUE_KEY> Bug分析结果

## 问题分类

SDK问题


## 问题现象

记录 Jira 中的问题。


## 判断原因

说明：

- Media调用哪个SDK接口
- Media传递什么参数
- 调用时机
- Media调用为什么正确
- SDK实际返回什么
- 正常应该是什么
- SDK返回如何导致最终异常


## 关键MediaLog

提供：

    Media调用
        ↓
    SDK返回
        ↓
    最终异常

相关日志。


## 相关Media源码

证明：

    Media调用方式符合当前代码设计


## 责任边界

说明：

    Media负责什么
    SDK负责什么
    为什么异常属于SDK责任范围


## 当前结论

如果无法确认 SDK 内部具体原因：

    当前Media侧证据指向SDK问题，
    SDK内部根因需要SDK侧进一步确认。


## 建议SDK侧确认

明确指出需要进一步确认的：

- SDK接口
- 参数
- 返回值
- Error Code
- Callback
- SDK状态


# 三十一、语音助手或第三方App问题结果格式

如果属于：

    语音助手或第三方App问题

生成：

    D:\workspace_ai\bug_results\<ISSUE_KEY>.md

格式：


# <ISSUE_KEY> Bug分析结果

## 问题分类

语音助手或第三方App问题


## 问题现象

记录 Jira 问题。


## 判断原因

说明：

- 第三方进行了什么操作
- Media收到了什么
- Media进行了什么处理
- Media处理为什么符合设计
- 为什么问题来源于第三方


## 关键MediaLog

提供 Media 侧观察到的第三方行为。


## 相关Media源码

必要时证明：

    Media收到请求后的处理符合设计


## 责任边界

说明：

    Media责任
        vs
    第三方责任


## 当前结论

如果无法通过 MediaLog 确认第三方内部原因：

    当前Media侧证据指向语音助手或第三方App问题，
    对方模块内部根因需要对应模块进一步确认。


## 建议对方确认

明确告诉对应模块：

    需要进一步确认什么

不要为了确认语音助手内部原因而分析 TSALog。


# 三十二、无法确认时的结果格式

如果存在：

- Jira信息不足
- 没有MediaLog
- MediaLog时间不匹配
- MediaLog缺失关键阶段
- 当前源码版本不匹配
- 无法建立责任边界

不要强行分类。

仍然生成：

    D:\workspace_ai\bug_results\<ISSUE_KEY>.md

其中写：

## 问题分类

暂无法确认


## 已确认信息

记录已经能够确认的事实。


## 当前证据

记录 Jira、MediaLog 和源码中已有证据。


## 缺失证据

说明当前缺少什么。


## 下一步

明确说明继续定位需要什么信息。


# 三十三、证据引用原则

bug_results 中的重要结论尽可能附带证据。

例如：

    15:20:03.125 Media调用 getSoundQuality(songId=xxx)

    15:20:03.242 SDK callback resultCode=-1001

然后解释：

    第一条日志证明Media已经正常发起请求。

    第二条日志证明异常结果来自SDK回调。

不要只粘贴日志而不解释意义。


# 三十四、不要过度引用日志

bug_results 是：

    Bug分析/解决结果

不是：

    原始日志备份

只保留支持结论的关键日志。

不要复制：

- 数百行日志
- 与问题无关的 ERROR
- 与问题时间无关的日志
- 大量重复日志


# 三十五、最终回复用户

分析结束后，首先告诉用户：

    问题分类：XXX问题

然后简要说明核心原因。

例如：

    问题分类：SDK问题

    Media在15:20:03正常调用XXX接口，
    参数和调用时机符合当前代码逻辑，
    但SDK回调返回XXX，
    随后导致页面XXX。

    当前Media侧证据指向SDK问题。


如果是 Media 分析模式：

说明：

    问题原因
    建议解决方案


如果是 Media 修复模式：

说明：

    问题原因
    实际修改方案
    修改了哪些文件
    实际执行了哪些验证


最后说明结果文件：

    Bug结果：
    D:\workspace_ai\bug_results\<ISSUE_KEY>.md


# 三十六、完整工作流

    用户输入：
    分析 / 修复 <ISSUE_KEY>
              ↓
    判断分析模式 / 修复模式
              ↓
    jira_fetch.py
              ↓
    D:\workspace_ai\log\<ISSUE_KEY>\
              ↓
    issue.md
              ↓
    理解Bug
              ↓
    找到MediaLog
              ↓
    忽略DTLog / TSALog
              ↓
    解压MediaLog
              ↓
    根据Jira时间定位关键日志
              ↓
    MediaLog → Media源码
              ↓
    分析上下游调用链
              ↓
    判断责任边界
              ↓
    ┌──────────────┬────────────┬──────────────┬────────────┐
    │              │            │              │            │
  系统问题       SDK问题       第三方问题       Media问题
    │              │            │              │
  不改Media      不改Media     不改Media        │
    │              │            │        ┌─────┴─────┐
    │              │            │        │           │
    │              │            │       分析        修复
    │              │            │        │           │
    │              │            │      不改代码    修改代码
    │              │            │        │           │
    └──────────────┴────────────┴────────┴─────┬─────┘
                                               ↓
                    D:\workspace_ai\bug_results\<ISSUE_KEY>.md
                                               ↓
                                          向用户汇报


# 三十七、核心规则

始终遵守：

1. 只分析 MediaLog。

2. 不分析 DTLog。

3. 不分析 TSALog。

4. 日志打印方不等于问题责任方。

5. 页面异常不等于 Media 一定有问题。

6. 根据调用链、输入输出和责任边界判断问题归属。

7. 没有证据不要猜测根因。

8. 系统问题不修改 Media 源码。

9. SDK问题不修改 Media 源码。

10. 语音助手或第三方App问题不修改 Media 源码。

11. Media问题在分析模式下只分析，不修改代码。

12. Media问题在修复模式下确认根因后再修改代码。

13. 修改 Media 时遵循最小修复原则。

14. 所有问题最终都生成：

        D:\workspace_ai\bug_results\<ISSUE_KEY>.md

15. Media修复模式必须记录：

        问题原因
        +
        实际解决方案
        +
        实际代码修改

16. 系统问题必须解释：

        为什么是系统问题

17. SDK问题必须解释：

        为什么是SDK问题

18. 语音助手或第三方App问题必须解释：

        为什么是第三方问题

19. 无法确认时允许输出：

        暂无法确认

    不要为了完成分类而制造结论。

20. 不要把“推测”写成“已确认”。

21. 没有实际执行验证时，不要声称“验证通过”。

22. 最终目标是建立：

        Jira现象
            ↓
        MediaLog证据
            ↓
        Media源码
            ↓
        调用链
            ↓
        责任边界
            ↓
        问题归属 / 根因
            ↓
        解决结果
            ↓
        bug_results