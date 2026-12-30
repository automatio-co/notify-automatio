FROM icinga/icinga2:2.16
USER root
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends python3 >/dev/null
USER icinga
