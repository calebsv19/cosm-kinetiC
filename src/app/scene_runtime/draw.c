#include "workspace_internal.h"
#include <math.h>
#include <stdio.h>
#include <string.h>

static struct json_object *at(struct json_object *o,int i) {
    return o?json_object_array_get_idx(o,(size_t)i):NULL;
}
static void label(SceneWorkspace *w,int x,int y,const char *s) {
    session_text_draw(&w->font,w->ui.host.renderer,2,x,y,(SDL_Color){224,232,243,255},s);
}
static void button(SceneWorkspace *w,int key,int x,int y,int width,const char *s,bool enabled) {
    session_ui_button(&w->ui,&w->font,(uint64_t)key,(SDL_Rect){x,y,width,32},s,enabled);
}
static void quantity(SceneWorkspace *w,struct json_object *o,const char *key,
                     const char *name,const char *unit,int y,double factor) {
    char line[256];
    snprintf(line,sizeof line,"%s: %.10g %s",name,json_object_get_double(scene_get(o,key))*factor,unit);
    label(w,760,y,line);
}

void scene_workspace_draw(SceneWorkspace *w) {
    SDL_Renderer *r=w->ui.host.renderer;
    SDL_SetRenderDrawColor(r,18,25,35,255);SDL_RenderClear(r);
    label(w,24,14,"Saved scene experiment | sr_block | stationary SI Z-up");
    int rev=json_object_get_int(scene_get(w->report,"selected_revision"));
    int head=json_object_get_int(scene_get(w->report,"head"));
    bool ready=w->report && !w->child;
    button(w,SCENE_OPEN,24,48,115,"Open path",!w->child);
    button(w,SCENE_PREVIOUS,149,48,95,"Previous",ready&&rev>0);
    button(w,SCENE_NEXT,254,48,85,"Next",ready&&rev<head);
    button(w,SCENE_HEAD,349,48,115,"Latest saved",ready);
    button(w,SCENE_RESUME,474,48,155,"Advance window",ready&&rev==head&&head<12);
    button(w,SCENE_SAVE,639,48,135,"Save copy to path",ready);
    button(w,SCENE_RENDER,784,48,150,"Render saved state",ready&&rev>0);
    char line[512];
    struct json_object *o=scene_get(w->report,"observation");
    if(!w->report) {
        label(w,24,112,"Opening is read-only. Drop a saved experiment directory or enter its path below.");
    } else {
        snprintf(line,sizeof line,"Accepted revision %d / %d | exact clock %lld / %lld s = %.3f s | view-only seek",
            rev,head,(long long)json_object_get_int64(scene_get(o,"time_ticks")),
            (long long)json_object_get_int64(scene_get(o,"ticks_per_second")),json_object_get_double(scene_get(o,"time_s")));
        label(w,24,96,line);
        const char *views[]={"Visual + collision","Fluid occupancy","Thermal support","Gas energy slice","Rendered image"};
        for(int i=0;i<5;i++) button(w,SCENE_VIEW+i,24+i*145,128,138,views[i],!w->child);
        label(w,24,174,w->view==4?
            "Exact saved-state render | static block and accepted smoke | no physics advancement":
            "X-Z section at y = 0.53125 m | x right, z up | domain [0,1] m");
        struct json_object *slice=scene_get(w->report,"slice");
        struct json_object *energy=scene_get(slice,"energy_j"),*mask=scene_get(slice,"mask"),*support=scene_get(slice,"support");
        double maximum=0;
        for(int i=0;i<256;i++) maximum=fmax(maximum,json_object_get_double(at(energy,i)));
        for(int z=0;z<16;z++) for(int x=0;x<16;x++) {
            int q=x+16*z;bool solid=json_object_get_int(at(mask,q))!=0;
            double t=maximum>0?json_object_get_double(at(energy,q))/maximum:0;
            Uint8 red=28,green=40,blue=55;
            if(w->view==3) {red=(Uint8)(25+210*t);green=(Uint8)(40+120*t);blue=80;}
            if(solid && w->view>0) {red=200;green=140;blue=65;}
            if(w->view==2 && json_object_get_int(at(support,q))) {red=220;green=65;blue=155;}
            SDL_SetRenderDrawColor(r,red,green,blue,255);
            SDL_Rect cell={24+x*42,200+(15-z)*28,41,27};SDL_RenderFillRect(r,&cell);
        }
        // Independent SR1 mesh/proxy corners match this grid-aligned block.
        // Outline does not acquire authority over the native cell mask above.
        SDL_Rect block={24+6*42,200+11*28,4*42,4*28};
        SDL_SetRenderDrawColor(r,70,220,235,255);SDL_RenderDrawRect(r,&block);
        if(w->view==0) {
            SDL_SetRenderDrawColor(r,235,165,65,255);
            for(int x=block.x;x<block.x+block.w;x+=8) {
                SDL_RenderDrawLine(r,x,block.y,x+3,block.y);
                SDL_RenderDrawLine(r,x,block.y+block.h,x+3,block.y+block.h);
            }
            for(int y=block.y;y<block.y+block.h;y+=8) {
                SDL_RenderDrawLine(r,block.x,y,block.x,y+3);
                SDL_RenderDrawLine(r,block.x+block.w,y,block.x+block.w,y+3);
            }
        }
        if(w->view!=4) button(w,SCENE_OBJECT,block.x+5,block.y+35,block.w-10,"Pick sr_block",!w->child);
        if(w->view==4) {
            SDL_Rect canvas={24,200,672,448};SDL_SetRenderDrawColor(r,30,35,42,255);SDL_RenderFillRect(r,&canvas);
            if(w->preview) {
                SDL_Rect image={80,214,560,420};SDL_RenderCopy(r,w->preview,NULL,&image);
            } else label(w,50,300,"Render a saved state to view its image here.");
        }
        if(w->view==4) snprintf(line,sizeof line,"Rendered accepted revision %d | concentration unchanged | object heat shown numerically",rev);
        else snprintf(line,sizeof line,"%s | mask: orange | heat support: magenta | gas max %.5g J/cell",views[w->view],maximum);
        label(w,24,658,line);
        const char *names[]={"x minus","x plus","y minus","y plus","z minus","z plus"};
        for(int i=0;i<6;i++) button(w,SCENE_REGION+i,24+i*112,690,106,names[i],!w->child);
        struct json_object *region=at(scene_get(scene_get(w->report,"geometry"),"regions"),w->region);
        const char *selected=json_object_get_string(scene_get(region,"region_id"));
        snprintf(line,sizeof line,"Region: %.70s | %.5g m2",selected?selected:"none",json_object_get_double(scene_get(region,"area_m2")));
        label(w,760,136,line);
        snprintf(line,sizeof line,"Normal: (%d, %d, %d)",json_object_get_int(at(scene_get(region,"normal"),0)),
            json_object_get_int(at(scene_get(region,"normal"),1)),json_object_get_int(at(scene_get(region,"normal"),2)));
        label(w,760,160,line);
        label(w,760,198,"Writer: Fluid owns gas and object heat");
        label(w,760,222,"Fire: live source | Render: observer");
        label(w,760,246,"Particle: separate SR2 recorded branch");
        label(w,760,270,"Collision: diagnostic | Thermal: not admitted");
        quantity(w,o,"temperature_k","Object temperature","K",310,1);
        quantity(w,o,"object_rise_k","Object change","microK",334,1e6);
        quantity(w,o,"gas_to_object_consumed_j","Consumed gas to object","microJ",358,1e6);
        quantity(w,o,"gas_stored_j","Gas stored","J",382,1);
        quantity(w,o,"source_input_j","Actual source input","J",406,1);
        quantity(w,o,"reservoir_outflow_j","Reservoir loss","J",430,1);
        quantity(w,o,"gas_object_closure_j","Energy balance residual","J",454,1);
        quantity(w,o,"source_frame_incoming_j","This frame incoming","J",488,1);
        quantity(w,o,"source_frame_delivered_j","This frame delivered","J",512,1);
        struct json_object *mass=scene_get(w->report,"smoke_mass_kg");
        quantity(w,mass,"independent_stored_kg","Stored smoke","microgram",544,1e9);
        quantity(w,mass,"independent_balance_kg","Smoke balance residual","kg",568,1);
        struct json_object *recorded=scene_get(w->report,"recorded_particle");
        label(w,760,600,json_object_get_boolean(scene_get(recorded,"available"))?
            "SR2 exact sample available; separate history":"SR2 time unavailable here; no extrapolation");
        label(w,760,624,"Heat: x-minus only | no impact transfer");
        label(w,760,646,"Thermal engine lacks this joint admission");
        const char *hash=json_object_get_string(scene_get(w->report,"physical_state_digest"));
        snprintf(line,sizeof line,"Checkpoint: %.42s...",hash?hash:"");label(w,760,684,line);
    }
    label(w,24,730,w->message);
    SDL_Rect path={24,766,1150,34};SDL_SetRenderDrawColor(r,35,47,63,255);SDL_RenderFillRect(r,&path);
    snprintf(line,sizeof line,"%s%.470s",w->typing?"> ":"Open / fresh save-copy path: ",w->path);
    label(w,30,771,line);
}
