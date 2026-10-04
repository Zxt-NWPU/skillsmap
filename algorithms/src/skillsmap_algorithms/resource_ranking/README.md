# algorithms/src/skillsmap_algorithms/resource_ranking

对正式 `ResourceCandidate` 作目标／范围匹配排序；匹配代理、访问状态、难度未知和质量依据分别呈现。

入口为 `api.rank_resources(context)`。排序不评定资源质量，不把节点映射字段塞入正式对象；小型来源样例见 `content/sources/member-b-resource-seed.json`。
