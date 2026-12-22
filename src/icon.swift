import AppKit
let out = URL(fileURLWithPath:CommandLine.arguments[1],isDirectory:true)
try FileManager.default.createDirectory(at:out,withIntermediateDirectories:true)
func col(_ n:Int)->NSColor{NSColor(srgbRed: CGFloat((n>>16)&255)/255, green:CGFloat((n>>8)&255)/255,blue:CGFloat(n&255)/255,alpha:1)}
for base in [16,32,128,256,512] {
 for mul in [1,2] {
 let dim=base*mul
 let img=NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:dim,pixelsHigh:dim,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
 NSGraphicsContext.saveGraphicsState()
 NSGraphicsContext.current=NSGraphicsContext(bitmapImageRep:img)
 let ctx=NSGraphicsContext.current!.cgContext
 ctx.scaleBy(x:Double(dim)/1024,y:Double(dim)/1024)
 func round(_ x:Double,_ y:Double,_ w:Double,_ h:Double,_ r:Double)->NSBezierPath{NSBezierPath(roundedRect:NSRect(x:x,y:y,width:w,height:h),xRadius:r,yRadius:r)}
 let sq=round(96,96,832,832,192)
 ctx.saveGState()
 ctx.setShadow(offset:CGSize(width:0,height:-14),blur:21,color: NSColor.black.withAlphaComponent(0.26).cgColor)
 col(0x126554).setFill();sq.fill()
 ctx.restoreGState()
 NSGradient(starting:col(0x06B895),ending:col(0x004F48))!.draw(in:sq, angle:-67)
 func bubble(_ b:NSBezierPath, _ a:CGPoint,_ p:CGPoint, _ c:CGPoint, _ color:NSColor){
 color.setFill();b.fill()
 let path=NSBezierPath();path.move(to:a);path.line(to:p);path.line(to:c);path.close();path.fill()
 }
 bubble(round(348,257,464,386,107), CGPoint(x:572,y:291),CGPoint(x:720,y:186),CGPoint(x:714,y:313),col(0x7BF5CD))
 ctx.saveGState()
 ctx.setShadow(offset:CGSize(width:0,height:-10),blur:24,color: col(0x003F36).withAlphaComponent(0.25).cgColor)
 bubble(round(210,369,528,399,116), CGPoint(x:298,y:444),CGPoint(x:302,y:279),CGPoint(x:506,y:432),.white)
 ctx.restoreGState()
 col(0x00836E).setFill()
 round(304,595,340,46,23).fill(); round(304,492,219,46,23).fill()
 NSGraphicsContext.restoreGraphicsState()
 let name="icon_\(base)x\(base)"+(mul==2 ? "@2x": "")+".png"
 try img.representation(using:.png,properties:[:])!.write(to:out.appendingPathComponent(name))
 }
}

