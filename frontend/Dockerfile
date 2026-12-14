FROM nginxinc/nginx-unprivileged:1.27-alpine

COPY index.html /usr/share/nginx/html/
COPY css /usr/share/nginx/html/css
COPY js /usr/share/nginx/html/js
# nginx.conf is a template: the base image renders it into conf.d at start-up,
# substituting only the variable named in NGINX_ENVSUBST_FILTER (nginx's own
# $uri etc. stay untouched). API_ORIGIN must be scheme://host[:port], no slash.
COPY nginx.conf /etc/nginx/templates/default.conf.template
ENV API_ORIGIN=http://localhost:8000 \
    NGINX_ENVSUBST_FILTER=^API_ORIGIN$

EXPOSE 8080
