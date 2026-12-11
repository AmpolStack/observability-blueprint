FROM node:22-slim

WORKDIR /app
COPY package.json next.config.mjs instrumentation.ts instrumentation.node.ts ./
RUN npm install --no-audit --no-fund

COPY app ./app
COPY lib ./lib
RUN npm run build

ENV NODE_ENV=production
EXPOSE 3000
CMD ["npm", "run", "start"]
