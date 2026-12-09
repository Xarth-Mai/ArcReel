---
id: reference_video/unit
category: video
title: 参考生视频
description: 参考生视频单元的完整提示词，由参考素材声明、单元正文、风格与负向约束三段组成。
stage: reference_video
invoked_by:
  kind: generation_task
  name: reference_video
applies_to: {}
slots:
  declarations: 第一段：主体绑定（<X>@图片N）、同一角色的形态声明与声音声明（@音频N）；无参考素材时为空
  v3_format: 正文采用 V3 结构时为 true，主体声明使用 subject_definitions 标题
  segment_storyboards: 整板参考路径使用英文的送模约束
  body: 第二段：单元正文，mention 已换成主体记号，台词记号已重组，旁白记号已丢弃
  sound: 整板 Ref2VA 的段级声场与配乐小节，置于画面约束之后
  style: 项目画风
  style_description: 项目风格描述
  co_present_characters: 同框的不同角色，本体与衍生合并计一个；不足两个时为空
  products: 随请求发出参考图的商品名，按首现顺序去重；无商品参考图时为空
protected: false
---
{% if declarations %}
{% if v3_format %}
subject_definitions:
{% endif %}
{{ declarations }}
{% endif %}

{{ body }}

{{ partial("shared/media_style") }}
{% if segment_storyboards %}
Deliver clean footage for the edit: keep subtitles, captions, production notes, watermarks and added logos out of the image. Preserve story-required text on physical objects.{% if co_present_characters %} Keep each visible performer distinct and present only once in the frame unless the shot explicitly calls for a duplicate.{% endif %}
{% if products %}

Preserve the appearance, proportions, material, packaging, text and logos of {{ products | join(", ") }} exactly as shown in their product references. Apply the project style to the rest of the image.
{% endif %}
{% else %}
{{ partial("reference_video/unit/avoid") }}
{% if products %}

商品高保真还原（最高优先级，优先于前述文字/Logo 禁止项）：画面中的商品{{ partial("reference_video/unit/lists/products") }}必须与商品参考图完全一致——{{ partial("shared/product_fidelity") }}，不得重新设计或美化商品本身；前述文字/Logo 禁止项仅指画面中不得凭空新增文字或 Logo，商品参考图自带的文字与 Logo须原样保留；项目画风只作用于商品以外的画面元素。
{% endif %}
{% endif %}
{% if sound %}

{{ sound }}
{% endif %}
