import type { LearningFootprintNode } from "../../../../../packages/contracts/api/contracts";
export const footprintLabels:Record<LearningFootprintNode['status'],string>={unknown:"暂无足迹",reported:"学习自述",practiced:"做过练习",project:"提交过作品",verified:"已核验",needs_work:"需要巩固",needs_recheck:"待更新",conflicted:"有待核对"};
export const footprintKinds={self_report:"自述",exercise:"练习",project:"作品",assessment:"检查"};
export type FootprintFilter="all"|"self_report"|"exercise"|"project"|"needs_recheck";
export function matchesFootprint(node:LearningFootprintNode,filter:FootprintFilter){
  return filter==="all" || (filter==="needs_recheck"?node.stale_count>0:node.counts[filter]>0);
}
