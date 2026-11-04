FROM ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends wine wine64 xvfb xauth unzip curl ca-certificates python3
ENV WINEDEBUG=-all WINEPREFIX=/wine WINEARCH=win64 WINEDLLOVERRIDES=mscoree,mshtml=
RUN curl -fsSL -o /tmp/py.zip https://www.nuget.org/api/v2/package/python/3.12.7 && mkdir /py && unzip -q /tmp/py.zip -d /py && rm /tmp/py.zip
RUN xvfb-run -a wineboot --init && wineserver -w
