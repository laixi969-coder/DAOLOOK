"use strict";
const platformURL = "/api/account/platforms";
const platformTitle = "我的模型平台";
const platformEmpty = "添加平台后，本账号的任务会优先使用它支持的模型。";
const platformRows = () => S.personalPlatforms || [];
async function personalPlatforms() {
  const user=S.boot.user.id, data=await api(platformURL);
  if(S.boot?.user?.id!==user)return;
  S.personalPlatforms=data.platforms;
  modal("个人 API 设置",platformCards(data.platforms),true);
}
const reloadPlatforms = personalPlatforms;
actions["personal-model-platforms"] = personalPlatforms;
