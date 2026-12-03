# Выкладка ArchVision AI в интернет (Render, бесплатно)

Итог: постоянная ссылка вида `https://archvision-ai.onrender.com`.

## 1. GitHub — загрузить код

1. Зарегистрируйтесь на https://github.com/signup (если аккаунта нет).
2. Создайте репозиторий: https://github.com/new → имя `archvision-ai` → **без** README, .gitignore и лицензии → *Create repository*.
3. В PowerShell (подставьте свой логин GitHub вместо `ВАШ_ЛОГИН`):

```powershell
git -C "C:\Users\destr\Projects\my-site" remote add origin https://github.com/ВАШ_ЛОГИН/archvision-ai.git
```

```powershell
git -C "C:\Users\destr\Projects\my-site" push -u origin main
```

При первом `push` откроется окно входа в GitHub — войдите в браузере.

## 2. Render — запустить сайт

1. Откройте https://render.com → *Get Started* → войдите **через GitHub**.
2. *New* → **Blueprint** → выберите репозиторий `archvision-ai` → *Connect*.
3. Render прочитает `render.yaml`. На вопрос про `ANTHROPIC_API_KEY` можно оставить пусто
   (тогда распознавание фото M1 пропускается, остальное работает) или вставить ключ Claude API.
4. *Apply* → сборка идёт 5–10 минут. Ссылка появится вверху страницы сервиса.

Если имя `archvision-ai` занято, Render добавит к адресу суффикс — смотрите точную ссылку на странице сервиса.

## Что важно знать про бесплатный план

- После ~15 минут без посетителей сайт «засыпает»; первое открытие занимает до минуты. Перед показом откройте ссылку заранее.
- Каталог примеров работает всегда. Аккаунты и загруженные фото хранятся в SQLite на диске сервера и **сбрасываются** при перезапуске
  или новой выкладке. Для постоянного хранения нужна база PostgreSQL (переменная `ARCHVISION_DATABASE_URL`).
- Обновить сайт: закоммитить изменения и выполнить `git push` — Render пересоберёт его сам.
