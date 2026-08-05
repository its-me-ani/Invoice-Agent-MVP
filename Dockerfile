FROM node:18-alpine AS builder

WORKDIR /app

COPY package*.json ./
# Clean install of dependencies
RUN npm ci || npm install

COPY . .

# Pass build arg VITE_API_URL to make sure the app compiles with correct backend URL
ARG VITE_API_URL
ENV VITE_API_URL=$VITE_API_URL

RUN npm run build

# Stage 2: Serve the compiled SPA using Nginx
FROM nginx:alpine
COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
