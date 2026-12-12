FROM node:22-alpine

WORKDIR /app

# Bundle hls.js locally so Smart TVs never stall on external CDNs
RUN apk add --no-cache curl \
 && curl -fsSL https://cdn.jsdelivr.net/npm/hls.js@1.5.15/dist/hls.min.js -o /app/hls.min.js

COPY wall/server.mjs wall/index.html wall/tv.html /app/

EXPOSE 80
CMD ["node", "--dns-result-order=ipv4first", "server.mjs"]
