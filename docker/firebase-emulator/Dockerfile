FROM node:20-alpine

RUN apk add --no-cache curl \
    && npm install -g firebase-tools@13.29.1 \
    && npm cache clean --force

WORKDIR /srv/firebase

COPY firebase.json .firebaserc ./

EXPOSE 9099 4000

CMD ["firebase", "emulators:start", "--only", "auth", "--project", "deadlinex-local"]
