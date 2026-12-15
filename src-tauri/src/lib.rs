// Learn more about Tauri commands at https://tauri.app/develop/calling-rust/
#[tauri::command]
fn greet(name: &str) -> String {
    format!("Hello, {}! You've been greeted from Rust!", name)
}

#[tauri::command]
async fn shrink_window_to_position(
    window: tauri::WebviewWindow,
    x: i32,
    y: i32,
) -> Result<(), String> {
    let monitor = window
        .current_monitor()
        .map_err(|error| error.to_string())?
        .or(window.primary_monitor().map_err(|error| error.to_string())?)
        .ok_or_else(|| "Unable to determine the current monitor.".to_string())?;
    let scale = monitor.scale_factor();
    let width = (150.0 * scale).round() as u32;
    let height = (150.0 * scale).round() as u32;

    window
        .set_size(tauri::PhysicalSize::new(width, height))
        .map_err(|error| error.to_string())?;
    window
        .set_position(tauri::PhysicalPosition::new(x, y))
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn hide_to_system_tray(window: tauri::WebviewWindow) -> Result<(), String> {
    window.hide().map_err(|error| error.to_string())
}

#[tauri::command]
fn capture_monitor_background(
    window: tauri::WebviewWindow,
    x: i32,
    y: i32,
    width: u32,
    height: u32,
) -> Result<String, String> {
    window.hide().map_err(|error| error.to_string())?;
    std::thread::sleep(std::time::Duration::from_millis(16));

    #[cfg(windows)]
    let capture = capture_monitor_png(x, y, width, height);
    #[cfg(not(windows))]
    let capture: Result<String, String> = Err("Desktop background capture is only available on Windows.".into());

    let show_result = window.show().map_err(|error| error.to_string());
    let focus_result = window.set_focus().map_err(|error| error.to_string());
    let image = capture?;
    show_result?;
    focus_result?;
    Ok(image)
}

#[cfg(windows)]
fn capture_monitor_png(x: i32, y: i32, width: u32, height: u32) -> Result<String, String> {
    use base64::Engine;
    use windows_sys::Win32::Graphics::Gdi::{
        BI_RGB, BITMAPINFO, BITMAPINFOHEADER, CAPTUREBLT, CreateCompatibleBitmap,
        CreateCompatibleDC, DIB_RGB_COLORS, DeleteDC, DeleteObject, GetDC, GetDIBits,
        ReleaseDC, SRCCOPY, SelectObject, SetStretchBltMode, StretchBlt, COLORONCOLOR,
    };

    if width == 0 || height == 0 {
        return Err("Cannot capture an empty monitor region.".into());
    }

    unsafe {
        let screen_dc = GetDC(std::ptr::null_mut());
        if screen_dc.is_null() {
            return Err("Could not access the desktop for background capture.".into());
        }
        let memory_dc = CreateCompatibleDC(screen_dc);
        if memory_dc.is_null() {
            ReleaseDC(std::ptr::null_mut(), screen_dc);
            return Err("Could not create a desktop capture context.".into());
        }
        let capture_width = width.div_ceil(2);
        let capture_height = height.div_ceil(2);
        let bitmap = CreateCompatibleBitmap(screen_dc, capture_width as i32, capture_height as i32);
        if bitmap.is_null() {
            DeleteDC(memory_dc);
            ReleaseDC(std::ptr::null_mut(), screen_dc);
            return Err("Could not allocate the desktop capture image.".into());
        }
        let old_bitmap = SelectObject(memory_dc, bitmap);
        SetStretchBltMode(memory_dc, COLORONCOLOR);
        let copied = StretchBlt(
            memory_dc, 0, 0, capture_width as i32, capture_height as i32,
            screen_dc, x, y, width as i32, height as i32, SRCCOPY | CAPTUREBLT,
        );
        SelectObject(memory_dc, old_bitmap);
        if copied == 0 {
            DeleteObject(bitmap);
            DeleteDC(memory_dc);
            ReleaseDC(std::ptr::null_mut(), screen_dc);
            return Err("Could not capture the desktop background.".into());
        }

        let mut bitmap_info: BITMAPINFO = std::mem::zeroed();
        bitmap_info.bmiHeader = BITMAPINFOHEADER {
            biSize: std::mem::size_of::<BITMAPINFOHEADER>() as u32,
            biWidth: capture_width as i32,
            biHeight: -(capture_height as i32),
            biPlanes: 1,
            biBitCount: 32,
            biCompression: BI_RGB,
            ..std::mem::zeroed()
        };
        let mut bgra = vec![0u8; capture_width as usize * capture_height as usize * 4];
        let rows = GetDIBits(
            memory_dc,
            bitmap,
            0,
            capture_height,
            bgra.as_mut_ptr().cast(),
            &mut bitmap_info,
            DIB_RGB_COLORS,
        );
        DeleteObject(bitmap);
        DeleteDC(memory_dc);
        ReleaseDC(std::ptr::null_mut(), screen_dc);
        if rows == 0 {
            return Err("Could not read the captured desktop image.".into());
        }

        let mut rgba = bgra;
        for pixel in rgba.chunks_exact_mut(4) {
            pixel.swap(0, 2);
            pixel[3] = 255;
        }
        let mut png_data = Vec::new();
        {
            let mut encoder = png::Encoder::new(&mut png_data, capture_width, capture_height);
            encoder.set_color(png::ColorType::Rgba);
            encoder.set_depth(png::BitDepth::Eight);
            encoder.set_compression(png::Compression::Fast);
            encoder.set_filter(png::Filter::NoFilter);
            let mut writer = encoder.write_header().map_err(|error| error.to_string())?;
            writer.write_image_data(&rgba).map_err(|error| error.to_string())?;
        }
        Ok(base64::engine::general_purpose::STANDARD.encode(png_data))
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .setup(|app| {
            use tauri::Manager;
            use tauri::menu::{Menu, MenuItem};
            use tauri::tray::{MouseButton, TrayIconBuilder, TrayIconEvent};

            let exit_item = MenuItem::with_id(app, "exit", "Exit", true, None::<&str>)?;
            let tray_menu = Menu::with_items(app, &[&exit_item])?;
            let tray_icon = tauri::image::Image::new(
                include_bytes!("../icons/jarvis-tray.rgba"),
                64,
                64,
            );
            TrayIconBuilder::new()
                .icon(tray_icon)
                .menu(&tray_menu)
                .tooltip("Jarvis")
                .show_menu_on_left_click(false)
                .on_menu_event(|app, event| {
                    if event.id() == "exit" {
                        app.exit(0);
                    }
                })
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::Click {
                        button: MouseButton::Left,
                        ..
                    } = event
                    {
                        if let Some(window) = tray.app_handle().get_webview_window("main") {
                            let _ = window.show();
                            let _ = window.set_focus();
                        }
                    }
                })
                .build(app)?;

            if let Some(window) = app.get_webview_window("main") {
                if let Some(monitor) = window.primary_monitor()? {
                    let scale = monitor.scale_factor();
                    let size = monitor.size();
                    let position = monitor.position();
                    let width = (150.0 * scale).round() as i32;
                    let height = (150.0 * scale).round() as i32;
                    let margin = (18.0 * scale).round() as i32;

                    window.set_size(tauri::PhysicalSize::new(
                        width as u32,
                        height as u32,
                    ))?;
                    window.set_position(tauri::PhysicalPosition::new(
                        position.x + size.width as i32 - width - margin,
                        position.y + size.height as i32 - height - margin,
                    ))?;
                }
                window.show()?;
                window.set_focus()?;
            }

            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            greet,
            shrink_window_to_position,
            hide_to_system_tray,
            capture_monitor_background,
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
