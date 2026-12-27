// 單一 GAME_RPG_ROOT 卡片載入入口（不複製卡片資料）
const fs = require('fs')
const path = require('path')

module.exports = function loadGameCards() {
  const root = (process.env.GAME_RPG_ROOT || '').trim()
  if (!root) {
    throw new Error(
      'GAME_RPG_ROOT is required; set it to the Game-RPG directory containing data/game_cards.json'
    )
  }
  const file = path.join(root, 'data', 'game_cards.json')
  if (!fs.existsSync(file)) {
    throw new Error(`Game-RPG cards not found: ${file}`)
  }
  return JSON.parse(fs.readFileSync(file, 'utf8'))
}
