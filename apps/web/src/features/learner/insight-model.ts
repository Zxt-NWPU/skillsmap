import type {BlindSpotNode} from "../../../../../packages/contracts/api/contracts";
export const blindLabels:Record<BlindSpotNode['status'],string>={unknown:"待了解",reported:"学习自述",practiced:"练习有反馈",needs_work:"需要巩固",needs_recheck:"待更新",verified:"已核验",conflicted:"有待核对"};
export type BlindFilter="all"|BlindSpotNode['status'];
