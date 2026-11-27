认证结果缓存了十分钟，用户在这期间被禁用，请求照样一路放行到下班：缓存键必须同时包含主体与策略版本，撤销必须立即失效，缓存必须有条目上限与过期时间，失败结果不得写入缓存，策略变更必须使旧条目失效，批量校验时每个请求独立判定，任何一个请求都不得复用另一个请求的缓存结果。

## 不变量

被禁用主体不会命中缓存。

缓存条目数不超过上限。

策略版本变化后旧条目不再可读。

## 字段表

| 字段 | 取值 |
| --- | --- |
| 所属领域 | 安全 |
| 子方向 | 认证与授权 |
| 任务类型 | Bugfix |
| 语言/框架 | Python 3, pytest |
| 环境可复现等级 | 无外部依赖 |

## 数据约定

subject 是主体标识字符串。policy_version 是策略版本字符串。resource 是被访问资源的路径字符串，以斜杠开头。

decision 是普通字典，包含 subject、allowed 和 reason 三个字段。allowed 为真表示放行，为假表示拒绝。

policy 是普通字典，包含 version、max_entries、ttl 和 cache_failures 四个字段。version 是策略版本，max_entries 是缓存条目上限，ttl 是条目存活秒数，cache_failures 表示是否允许缓存失败结果。

store 是普通字典，键为缓存键，值为缓存条目。条目包含 key、subject、policy_version、decision、stored_at 和 expires_at 六个字段。

build_key 返回包含主体、策略版本和资源的缓存键，不同的问题不得得到同一个键，键不得因字段拼接而产生碰撞。

get 在命中且未过期且策略版本一致时返回缓存的 decision，否则返回空字典，过期条目应被删除。

put 在结果不是失败结果时写入条目并返回该条目，写入后条目数不得超过 max_entries，超过时淘汰最早写入的条目。失败结果以及缺少有效上限或有效过期的策略不写入，返回空字典。

invalidate 删除该主体的全部条目并返回删除数量。

check_version 在条目的策略版本与给定版本一致时返回真。

check_failure 在 decision 的 allowed 不为真时返回真。

validate_policy 返回问题列表，分别针对缺少有效上限、缺少有效过期以及允许缓存失败结果。

cache_batch 返回 results，每项包含 index、key、decision 和 hit，key 与 decision 都按该请求单独计算，不得复用其他请求的结果。

## 运行

python -m pytest tests -q