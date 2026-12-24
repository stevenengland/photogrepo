# sourced by e1/e2/e3. D = docker command (host, or inside the LXC container), S = how to run the service once
say() { echo; echo "== $*"; }
app() { c=$1; shift; $D exec -u 1000:1000 $c sh -c "$*"; }
user_actions() {
  app dep-a 'cd /live/view/2024; ls -ln | sed -n "2,3p" | cut -c1-60; for i in 1 2 3 4 5 6; do cat p$i.jpg; done | md5sum | cut -c1-8; rm p1.jpg && echo delete ok; echo new > up.jpg && echo upload ok; echo more >> p2.jpg && echo edit ok'
  app dep-b 'cd /live/view/2024; mv p3.jpg mine.jpg && echo rename ok; mkdir ../neu && mv p4.jpg ../neu/ && echo move ok; chmod 600 p5.jpg && echo chmod ok'
}
show() { for c in dep-a dep-b; do echo "$c: $(app $c 'cd /live/view && find . -type f | sort | tr "\n" " "; cat 2024/up.jpg')"; done; echo "a, edited p2: $(app dep-a 'tail -c 5 /live/view/2024/p2.jpg')   b, original p2: $(app dep-b 'tail -c 9 /live/view/2024/p2.jpg')   b, renamed: $(app dep-b 'head -c 7 /live/view/2024/mine.jpg')"; }
