#include "system/includes.h"
#include "media/includes.h"
#include "app_config.h"
#include "tone_player.h"
#include "asm/charge.h"
#include "app_charge.h"
#include "app_main.h"
#include "ui_manage.h"
#include "vm.h"
#include "app_chargestore.h"
#include "user_cfg.h"
#include "ui/ui_api.h"
#include "app_task.h"
#include "key_event_deal.h"


#define LOG_TAG_CONST       APP_IDLE
#define LOG_TAG             "[APP_IDLE]"
#define LOG_ERROR_ENABLE
#define LOG_DEBUG_ENABLE
#define LOG_INFO_ENABLE
/* #define LOG_DUMP_ENABLE */
#define LOG_CLI_ENABLE
#include "debug.h"


static void  lcd_ui_power_on_timeout(void *p)
{
#if (TCFG_SPI_LCD_ENABLE)
    /* sys_key_event_enable(); */
    /* logo_time = timer_get_ms(); */
    /* while (timer_get_ms() - logo_time <= 2 * 1000) { //显示开机logo */
    /* os_time_dly(10); */
    /* } */

    UI_HIDE_WINDOW(ID_WINDOW_POWER_ON);
    UI_SHOW_WINDOW(ID_WINDOW_MAIN);
#if TCFG_APP_BT_EN
    app_task_switch_to(APP_BT_TASK);
#else
    app_task_switch_to(APP_MUSIC_TASK);
#endif
#endif

}

static void  lcd_ui_power_on()
{
#if (TCFG_SPI_LCD_ENABLE)
    int logo_time = 0;
    UI_SHOW_WINDOW(ID_WINDOW_POWER_ON);
    sys_timeout_add(NULL, lcd_ui_power_on_timeout, 1000);
#endif
}

static int power_on_init(void)
{
    ///有些需要在开机提示完成之后再初始化的东西， 可以在这里初始化
#if (TCFG_SPI_LCD_ENABLE)
    lcd_ui_power_on();//由ui决定切换的模式
    return 0;
#endif

#if TCFG_APP_BT_EN
    app_task_switch_to(APP_BT_TASK);
#else

#if TCFG_USB_APPLE_DOCK_EN //苹果iap协议使用pc模式
    app_task_switch_to(APP_PC_TASK);
#else
    app_task_switch_to(APP_SLEEP_TASK);
    /* app_task_switch_to(APP_PC_TASK); */
    /* app_task_switch_to(APP_MUSIC_TASK); */
    /* app_task_switch_to(APP_IDLE_TASK); */
    /* app_task_switch_to(APP_LINEIN_TASK);//如果带检测，设备不在线，则不跳转 */
#endif

#endif

    return 0;
}

static int power_on_unint(void)
{

    tone_play_stop();
    UI_HIDE_CURR_WINDOW();
    return 0;
}






static int poweron_sys_event_handler(struct sys_event *event)
{
    switch (event->type) {
    case SYS_KEY_EVENT:
        break;
    case SYS_BT_EVENT:
        break;
    case SYS_DEVICE_EVENT:
        break;
    default:
        return false;
    }
    return false;
}


static void  tone_play_end_callback(void *priv, int flag)
{
    int index = (int)priv;

    if (APP_POWERON_TASK != app_get_curr_task()) {
        log_error("tone callback task out \n");
        return;
    }

    switch (index) {
    case IDEX_TONE_POWER_ON:
        power_on_init();
        break;
    }
}


/* custom: delayed power-on tone */
#define POWERON_TONE_DELAY_MS   1000
static void poweron_tone_start(void *priv)
{
    if (APP_POWERON_TASK != app_get_curr_task()) {
        return;
    }
    int err = tone_play_with_callback_by_name(tone_table[IDEX_TONE_POWER_ON], 1, tone_play_end_callback, (void *)IDEX_TONE_POWER_ON);
    if (err) {
        power_on_init();    /* tone could not play: continue start-up anyway */
    }
}

/* custom: the DAC output jumps to its bias level (thump) the first time audio reaches it.
 * Play the power-on tone once at volume 0 right at boot so the DAC powers up (and thumps)
 * immediately, then play the real tone shortly after on an already-settled output. */
#define POWERON_WARMUP_MS             200   /* custom: silent warm-up is cut after this, not played to the end */
#define POWERON_TONE_AFTER_WARMUP_MS  300   /* settle time before the real tone -> tone starts ~0.5 s after boot */
extern u8 get_tone_vol(void);
static u8 poweron_warmup_active;
static void poweron_warmup_end(void *priv, int flag)
{
    poweron_warmup_active = 0;
    app_var.wtone_volume = get_tone_vol();        /* restore normal tone volume */
    sys_timeout_add(NULL, poweron_tone_start, POWERON_TONE_AFTER_WARMUP_MS);
}
static void poweron_warmup_cut(void *priv)
{
    if (poweron_warmup_active) {
        tone_play_stop();                         /* end callback (poweron_warmup_end) still runs */
    }
}
static void poweron_dac_warmup(void)
{
    app_var.wtone_volume = 0;                     /* silent */
    poweron_warmup_active = 1;
    int err = tone_play_with_callback_by_name(tone_table[IDEX_TONE_POWER_ON], 1, poweron_warmup_end, NULL);
    if (!err) {
        sys_timeout_add(NULL, poweron_warmup_cut, POWERON_WARMUP_MS);
    }
    if (err) {
        poweron_warmup_active = 0;
        app_var.wtone_volume = get_tone_vol();
        sys_timeout_add(NULL, poweron_tone_start, POWERON_TONE_DELAY_MS);
    }
}

void app_poweron_task()
{
    int msg[32];

    UI_SHOW_MENU(MENU_POWER_UP, 0, 0, NULL);

    /* custom: start the power-on tone after a delay so it is not mixed with the power-up thump */
    poweron_dac_warmup();
    /* if (err) { //提示音没有,播放失败，直接init流程 */
    /* power_on_init(); */
    /* } */


    while (1) {
        app_task_get_msg(msg, ARRAY_SIZE(msg), 1);
        switch (msg[0]) {
        case APP_MSG_SYS_EVENT:
            if (poweron_sys_event_handler((struct sys_event *)(msg + 1)) == false) {
                app_default_event_deal((struct sys_event *)(&msg[1]));    //由common统一处理
            }
            break;
        default:
            break;
        }

        if (app_task_exitting()) {
            power_on_unint();
            return;
        }
    }

}

