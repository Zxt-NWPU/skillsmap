import {Position,type Node} from "@xyflow/react";

export const skillNodeSize={width:180,height:166};
/** Initial edge anchors are part of the node, before DOM observation runs.
 * ReactFlow replaces these fallback anchors with actual measured handles.
 */
export function initialHandles(vertical:boolean):NonNullable<Node['handles']>{
  const {width,height}=skillNodeSize;
  const point={top:{x:width/2-.5,y:-.5},right:{x:width-.5,y:height/2-.5},
    bottom:{x:width/2-.5,y:height-.5},left:{x:-.5,y:height/2-.5}};
  const handles=([Position.Top,Position.Right,Position.Bottom,Position.Left]).flatMap(position=>
    (["source","target"] as const).map(type=>({id:`${type}-${position}`,type,position,...point[position],width:1,height:1})));
  const source=vertical?Position.Bottom:Position.Right,target=vertical?Position.Top:Position.Left;
  return [...handles,{id:null,type:"source",position:source,...point[source],width:1,height:1},
    {id:null,type:"target",position:target,...point[target],width:1,height:1}];
}
