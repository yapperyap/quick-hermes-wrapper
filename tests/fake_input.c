/* Private-compositor test input only. Never connect to the user's display. */
#include <wayland-client.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include "fake-input-client-protocol.h"
static struct org_kde_kwin_fake_input *device;
static void global(void *data,struct wl_registry *r,uint32_t name,const char *iface,uint32_t ver){
 if(!strcmp(iface,"org_kde_kwin_fake_input"))device=wl_registry_bind(r,name,&org_kde_kwin_fake_input_interface,ver<6?ver:6);
}
static void removed(void *data,struct wl_registry *r,uint32_t name){}
int main(int argc,char **argv){
 const char *display=getenv("WAYLAND_DISPLAY");
 if(!display||strcmp(display,"overlay-test")){fprintf(stderr,"Refusing input outside overlay-test\n");return 2;}
 struct wl_display *d=wl_display_connect(NULL);if(!d)return 3;
 struct wl_registry *r=wl_display_get_registry(d);struct wl_registry_listener listener={global,removed};wl_registry_add_listener(r,&listener,NULL);wl_display_roundtrip(d);
 if(!device){fprintf(stderr,"Private compositor has no fake-input protocol\n");return 4;}
 org_kde_kwin_fake_input_authenticate(device,"Overlay regression test","Input in isolated virtual compositor only");wl_display_roundtrip(d);usleep(180000);
 if(argc==4&&!strcmp(argv[1],"click")){
 org_kde_kwin_fake_input_pointer_motion_absolute(device,wl_fixed_from_double(atof(argv[2])),wl_fixed_from_double(atof(argv[3])));wl_display_roundtrip(d);usleep(80000);
 org_kde_kwin_fake_input_button(device,272,1);wl_display_roundtrip(d);usleep(50000);org_kde_kwin_fake_input_button(device,272,0);
 }else if(argc==5&&!strcmp(argv[1],"scroll")){
 org_kde_kwin_fake_input_pointer_motion_absolute(device,wl_fixed_from_double(atof(argv[2])),wl_fixed_from_double(atof(argv[3])));wl_display_roundtrip(d);usleep(80000);
 org_kde_kwin_fake_input_axis(device,0,wl_fixed_from_double(atof(argv[4])));
 }else if(argc==7&&!strcmp(argv[1],"drag")){
 double x0=atof(argv[2]),y0=atof(argv[3]),x1=atof(argv[4]),y1=atof(argv[5]);int steps=atoi(argv[6]);
 org_kde_kwin_fake_input_pointer_motion_absolute(device,wl_fixed_from_double(x0),wl_fixed_from_double(y0));wl_display_roundtrip(d);usleep(80000);
 org_kde_kwin_fake_input_button(device,272,1);wl_display_roundtrip(d);usleep(80000);
 for(int i=1;i<=steps;i++){org_kde_kwin_fake_input_pointer_motion_absolute(device,wl_fixed_from_double(x0+(x1-x0)*i/steps),wl_fixed_from_double(y0+(y1-y0)*i/steps));wl_display_roundtrip(d);usleep(30000);}
 usleep(80000);org_kde_kwin_fake_input_button(device,272,0);
 }else if(argc==6&&!strcmp(argv[1],"hscroll")){
 org_kde_kwin_fake_input_pointer_motion_absolute(device,wl_fixed_from_double(atof(argv[2])),wl_fixed_from_double(atof(argv[3])));wl_display_roundtrip(d);usleep(80000);
 org_kde_kwin_fake_input_axis(device,atoi(argv[5]),wl_fixed_from_double(atof(argv[4])));
 }else if(argc>=3&&!strcmp(argv[1],"chord")){
 for(int i=2;i<argc;i++){org_kde_kwin_fake_input_keyboard_key(device,atoi(argv[i]),1);wl_display_roundtrip(d);usleep(50000);}
 for(int i=argc-1;i>=2;i--){org_kde_kwin_fake_input_keyboard_key(device,atoi(argv[i]),0);wl_display_roundtrip(d);usleep(30000);}
 }else if(argc==3&&(!strcmp(argv[1],"key")||!strcmp(argv[1],"meta")||!strcmp(argv[1],"meta-shift")||!strcmp(argv[1],"ctrl-meta-shift"))){
 int ctrl=!strcmp(argv[1],"ctrl-meta-shift");
 int shift=ctrl||!strcmp(argv[1],"meta-shift");
 int meta=shift||!strcmp(argv[1],"meta");
 if(ctrl){org_kde_kwin_fake_input_keyboard_key(device,29,1);wl_display_roundtrip(d);usleep(50000);}
 if(meta){org_kde_kwin_fake_input_keyboard_key(device,125,1);wl_display_roundtrip(d);usleep(50000);}
 if(shift){org_kde_kwin_fake_input_keyboard_key(device,42,1);wl_display_roundtrip(d);usleep(50000);}
 org_kde_kwin_fake_input_keyboard_key(device,atoi(argv[2]),1);wl_display_roundtrip(d);usleep(50000);org_kde_kwin_fake_input_keyboard_key(device,atoi(argv[2]),0);
 if(shift)org_kde_kwin_fake_input_keyboard_key(device,42,0);
 if(meta)org_kde_kwin_fake_input_keyboard_key(device,125,0);
 if(ctrl)org_kde_kwin_fake_input_keyboard_key(device,29,0);
 }else return 5;
 wl_display_roundtrip(d);usleep(80000);wl_display_disconnect(d);return 0;
}
